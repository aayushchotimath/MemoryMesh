"""Deterministic identifiers and normalization.

The entity normalization approach is adapted from graphify/ids.py (Apache-2.0).
See NOTICE for attribution.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from typing import Any, Iterable, Mapping

_WS = re.compile(r"\s+")
_SCOPE_SPLIT = re.compile(r";\s*")


def norm_label(value: str) -> str:
    """Normalize a human label for exact/alias comparison."""

    text = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    text = text.replace("_", " ").replace("-", " ")
    text = _WS.sub(" ", text)
    return text.strip(" .")


def norm_predicate(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    text = re.sub(r"[\s\-]+", "_", text)
    text = re.sub(r"[^a-z0-9_]", "", text)
    return text.strip("_")


def norm_token(value: str) -> str:
    return norm_label(value)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


def stable_id(prefix: str, *parts: Any, length: int = 20) -> str:
    payload = "\x1f".join(str(part) for part in parts)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:length]
    return f"{prefix}_{digest}"


def entity_id(project_id: str, entity_type: str, label: str) -> str:
    return stable_id("ent", project_id, entity_type, norm_label(label))


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def evidence_id(project_id: str, source_uri: str, source_location: str | None, digest: str) -> str:
    return stable_id("ev", project_id, source_uri, source_location or "", digest)


def scope_key(scope: Mapping[str, str] | None) -> str:
    """Canonical scope string, e.g. ``env=production;region=eu``."""

    if not scope:
        return ""
    items = []
    for key, value in scope.items():
        key_s = str(key).strip().lower()
        value_s = str(value).strip()
        if key_s and value_s:
            items.append(f"{key_s}={value_s}")
    return ";".join(sorted(items))


def parse_scope(key: str | None) -> dict[str, str]:
    if not key:
        return {}
    out: dict[str, str] = {}
    for part in _SCOPE_SPLIT.split(key):
        if "=" in part:
            name, value = part.split("=", 1)
            out[name.strip()] = value.strip()
    return out


def scope_env(key: str | None) -> str | None:
    value = parse_scope(key).get("env")
    return value.lower() if value else None


def idempotency_key(
    project_id: str,
    subject_id: str,
    predicate: str,
    object_value: str,
    scope: str,
    valid_from: str,
    evidence_hashes: Iterable[str],
) -> str:
    payload = {
        "project": project_id,
        "subject": subject_id,
        "predicate": predicate,
        "object": object_value,
        "scope": scope,
        "valid_from": valid_from,
        "evidence": sorted(set(evidence_hashes)),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def fingerprint(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
