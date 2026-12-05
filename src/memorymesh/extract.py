"""Rule-based claim extraction with an optional Gemini path.

The rule-based extractor is the default and needs no network. Gemini is used
only when a key is configured and the caller explicitly asks for it; on any
failure the caller falls back to the deterministic rules.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from dateutil import parser as date_parser

from .clock import today_iso
from .models import CandidateFact, EvidenceIn

SUBJECTS: list[tuple[str, str, str]] = [
    ("production backend", "backend", "service"),
    ("production cache", "cache", "service"),
    ("legacy worker", "legacy-worker", "service"),
    ("legacy-worker", "legacy-worker", "service"),
    ("auth service", "auth-service", "service"),
    ("search api", "search-api", "service"),
    ("backend", "backend", "service"),
    ("cache", "cache", "service"),
    ("worker", "worker", "service"),
    ("api", "api", "service"),
]

OBJECTS: list[tuple[str, str]] = [
    ("Python 3.13", "uses_runtime"),
    ("Python 3.12", "uses_runtime"),
    ("Python 3.11", "uses_runtime"),
    ("Python 3.10", "uses_runtime"),
    ("PostgreSQL", "uses_database"),
    ("SQLite", "uses_database"),
    ("Elasticsearch", "uses_database"),
    ("Memcached", "uses_cache"),
    ("Valkey", "uses_cache"),
    ("Redis", "uses_cache"),
    ("S3", "depends_on"),
]

MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
)
DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
MONTH_DATE_RE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})(?:,\s*(20\d{{2}}))?\b", re.I)
SOURCE_RE = re.compile(r"(?:source|per|according to)\s*[:\-]?\s*([^\r\n;]+)", re.I)


GENERIC_SUBJECT_RE = re.compile(
    r"^(?:on\s+)?(?:20\d{2}-\d{2}-\d{2}|[A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)?\s*[:,]?\s*"
    r"(?:a\s+teammate\s+claims\s+|someone\s+claims\s+|issue\s+claims\s+)?"
    r"(?:production|prod|staging|development|dev|test)?\s*"
    r"([A-Za-z][A-Za-z0-9_.-]{1,40}(?:\s+(?:service|worker|client|server|gateway|engine|cli))?)\s+"
    r"(?:still\s+)?(?:uses|migrated\s+to|switched\s+to|upgraded\s+to|moved\s+to|now\s+uses|depends\s+on|requires)\b",
    re.I,
)


def _subject(text: str) -> tuple[str, str] | None:
    lowered = text.lower()
    for phrase, label, entity_type in SUBJECTS:
        if re.search(rf"\b{re.escape(phrase)}\b", lowered):
            return label, entity_type
    match = GENERIC_SUBJECT_RE.search(text.strip())
    if match:
        raw = match.group(1).strip()
        if raw.lower() not in {"it", "this", "that", "system", "team", "teammate"}:
            return raw.replace(" ", "-"), "service"
    return None


def _objects(text: str) -> list[tuple[str, str]]:
    lowered = text.lower()
    found: list[tuple[int, str, str]] = []
    for phrase, predicate in OBJECTS:
        index = lowered.find(phrase.lower())
        if index >= 0:
            found.append((index, phrase, predicate))
    # Generic runtime versions such as "Python 3.14" or "Node 22".
    for match in re.finditer(r"\b(Python|Node|Java|Ruby|Go)\s+(\d+(?:\.\d+)*)\b", text, re.I):
        phrase = f"{match.group(1)} {match.group(2)}"
        if not any(item[1].lower() == phrase.lower() for item in found):
            found.append((match.start(), phrase, "uses_runtime"))
    found.sort(key=lambda item: item[0])
    return [(phrase, predicate) for _, phrase, predicate in found]


def _explicit_date(text: str, default_year: str) -> str | None:
    iso = DATE_RE.search(text)
    if iso:
        return iso.group(1)
    month = MONTH_DATE_RE.search(text)
    if month:
        month_name, day, year = month.groups()
        year = year or default_year
        try:
            return date_parser.parse(f"{month_name} {day} {year}").date().isoformat()
        except (ValueError, OverflowError):
            pass
    return None


def _date(text: str, default_date: str) -> str:
    return _explicit_date(text, default_date[:4]) or default_date


def _source(text: str, fallback: str | None) -> tuple[str, str, str]:
    match = SOURCE_RE.search(text)
    uri = match.group(1).strip().rstrip("., ") if match else (fallback or "manual://text-entry")
    lowered = text.lower()
    if any(word in lowered for word in ("slack", "thread", "rumor", "rumour", "claims", "reported")):
        kind, trust = "conversation", "untrusted"
    elif any(word in lowered for word in ("adr", "wiki", "docs/", "document", "runbook")):
        kind, trust = "doc", "reviewed"
    else:
        kind, trust = "human", "untrusted"
    return uri, kind, trust


def _change(text: str) -> str:
    lowered = text.lower()
    if any(
        marker in lowered
        for marker in ("migrated", "switched", "upgraded", "replaced", "moved to", "now uses")
    ):
        return "supersede"
    return "assert"


def _claim_text(line: str) -> str:
    text = line.strip()
    text = re.sub(r"^\s*(?:on\s+)?(?:20\d{2}-\d{2}-\d{2}|\w+\s+\d{1,2}(?:,\s*20\d{2})?)\s*[:,]\s*", "", text, flags=re.I)
    return text.rstrip(" .") + "." if text else text


def extract_rule_based(
    text: str,
    default_date: str | None = None,
    default_source_uri: str | None = None,
    actor: str = "human:text-entry",
    default_env: str = "production",
) -> list[CandidateFact]:
    default_date = default_date or today_iso()
    candidates: list[CandidateFact] = []
    lines = [
        line
        for line in re.split(
            r"[\r\n]+|(?<=[.!?])\s+(?!(?:source|per|according to)\b)",
            text or "",
            flags=re.I,
        )
        if line.strip()
    ]
    for line in lines:
        subject = _subject(line)
        objects = _objects(line)
        if not subject or not objects:
            continue
        # For "from X to Y" / "migrated to Y", the last object is the target.
        obj, predicate = objects[-1]
        lowered = line.lower()
        if "depends on" in lowered:
            predicate = "depends_on"
        elif any(word in lowered for word in ("cache", "redis", "valkey", "memcached")):
            predicate = "uses_cache"
        elif any(word in lowered for word in ("database", "postgres", "sqlite", "elasticsearch")):
            predicate = "uses_database"
        env = default_env
        if "staging" in lowered:
            env = "staging"
        elif "production" in lowered or "prod" in lowered:
            env = "production"
        elif "development" in lowered or " dev " in lowered:
            env = "development"
        explicit_date = _explicit_date(line, default_date[:4])
        date = explicit_date or default_date
        source_uri, source_kind, trust = _source(line, default_source_uri)
        is_claim = any(word in lowered for word in ("claims", "rumor", "rumour", "reported", "still uses"))
        confidence = 0.55 if is_claim else (0.9 if trust == "reviewed" else 0.78)
        authority = 0.35 if is_claim else (0.85 if trust == "reviewed" else 0.6)
        object_type = "technology"
        candidates.append(
            CandidateFact(
                subject=subject[0],
                subject_type=subject[1],
                predicate=predicate,
                object=obj,
                object_type=object_type,
                scope={"env": env},
                valid_from=date,
                confidence=confidence,
                authority=authority,
                change=_change(line),
                statement=_claim_text(line),
                evidence=[
                    EvidenceIn(
                        source_kind=source_kind,  # type: ignore[arg-type]
                        source_uri=source_uri,
                        source_location="text entry",
                        source_date=explicit_date,
                        excerpt=line.strip(),
                        trust_level=trust,  # type: ignore[arg-type]
                        extractor="rule-based/0.1",
                        actor=actor,
                    )
                ],
                actor=actor,
            )
        )
    return candidates


def gemini_available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def extract_with_gemini(
    text: str,
    default_date: str | None = None,
    default_source_uri: str | None = None,
    actor: str = "human:gemini",
) -> list[CandidateFact]:
    """Optional Gemini extraction. Raises on failure so callers can fall back."""

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    model = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")
    default_date = default_date or today_iso()
    prompt = (
        "Extract engineering claims from the text. Return ONLY a JSON array. "
        "Each item: subject, subject_type, predicate, object, object_type, env, valid_from, "
        "confidence (0-1), authority (0-1), change (assert|supersede), source_uri, excerpt. "
        "Use predicates such as uses_runtime, uses_cache, uses_database, depends_on, owned_by. "
        f"Dates default to {default_date}. Text:\n{text}"
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={api_key}"
    )
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Gemini request failed: {exc}") from exc
    try:
        raw = payload["candidates"][0]["content"]["parts"][0]["text"]
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
        items: list[dict[str, Any]] = json.loads(raw)
    except (KeyError, IndexError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Gemini returned an unexpected payload: {exc}") from exc

    candidates: list[CandidateFact] = []
    for item in items:
        try:
            candidates.append(
                CandidateFact(
                    subject=str(item["subject"]),
                    subject_type=str(item.get("subject_type", "service")),
                    predicate=str(item["predicate"]),
                    object=str(item["object"]),
                    object_type=str(item.get("object_type", "technology")),
                    scope={"env": str(item.get("env", "production"))},
                    valid_from=str(item.get("valid_from", default_date)),
                    confidence=float(item.get("confidence", 0.7)),
                    authority=float(item.get("authority", 0.5)),
                    change=str(item.get("change", "assert")),  # type: ignore[arg-type]
                    statement=str(item.get("excerpt", "")),
                    evidence=[
                        EvidenceIn(
                            source_kind="doc",
                            source_uri=str(item.get("source_uri") or default_source_uri or "manual://gemini-entry"),
                            source_location="Gemini extraction",
                            excerpt=str(item.get("excerpt", text[:500])),
                            trust_level="untrusted",
                            extractor="gemini/" + model,
                            actor=actor,
                        )
                    ],
                    actor=actor,
                )
            )
        except (ValueError, TypeError):
            continue
    return candidates
