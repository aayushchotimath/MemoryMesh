"""Temporal retrieval, contextual search, timelines, and explanations."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Iterable

from rapidfuzz import fuzz

from . import ACTIVE_STATUSES, HISTORICAL_STATUSES
from .arbitration import recency_score
from .clock import in_interval, to_date_str, to_timestamp_str
from .config import DEFAULT_PROJECT
from .ids import norm_label, parse_scope
from .policy import defaults as policy_defaults
from .policy import load_policies, predicate_config

FACT_SQL = """
SELECT f.*,
       se.label AS subject_label,
       se.entity_type AS subject_type,
       se.norm_label AS subject_norm,
       oe.label AS object_entity_label,
       oe.entity_type AS object_entity_type,
       oe.norm_label AS object_entity_norm,
       (SELECT COUNT(*) FROM fact_evidence fe WHERE fe.fact_id=f.fact_id) AS evidence_count
FROM facts f
JOIN entities se ON se.entity_id = f.subject_id
LEFT JOIN entities oe ON oe.entity_id = f.object_entity_id
"""

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "what", "which", "who", "whom", "whose", "how", "does", "do", "did",
    "use", "uses", "used", "using", "currently", "current", "now", "tell",
    "me", "about", "of", "for", "to", "in", "on", "at", "and", "or", "with",
    "by", "from", "please", "show", "give", "list", "any", "there", "still",
}

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._/-]*")
ENV_WORDS = {
    "production": "production",
    "prod": "production",
    "staging": "staging",
    "stage": "staging",
    "development": "development",
    "dev": "development",
    "test": "test",
    "testing": "test",
}


def tokenize(text: str, drop_stopwords: bool = True) -> list[str]:
    tokens = TOKEN_RE.findall((text or "").lower())
    if drop_stopwords:
        tokens = [token for token in tokens if token not in STOPWORDS]
    return tokens


def _evidence_for(conn: sqlite3.Connection, fact_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT e.*, fe.role, fe.weight FROM fact_evidence fe "
        "JOIN evidence e ON e.evidence_id=fe.evidence_id "
        "WHERE fe.fact_id=? ORDER BY e.captured_at, e.source_uri",
        (fact_id,),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for row in rows:
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
            if not isinstance(metadata, dict):
                metadata = {}
        except (TypeError, json.JSONDecodeError):
            metadata = {}
        source_date = metadata.get("source_date") or None
        items.append(
            {
                "evidence_id": row["evidence_id"],
                "source_kind": row["source_kind"],
                "source_uri": row["source_uri"],
                "source_location": row["source_location"],
                "source_date": source_date,
                "content_hash": row["content_hash"],
                "excerpt": row["excerpt"],
                "captured_at": row["captured_at"],
                "trust_level": row["trust_level"],
                "actor": row["actor"],
                "extractor": row["extractor"],
                "role": row["role"],
                "metadata": metadata,
            }
        )
    return items


def row_to_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    obj = (
        row["object_entity_label"]
        if row["object_kind"] == "entity"
        else (row["object_literal"] if row["object_kind"] == "literal" else row["object_json"])
    )
    scope = parse_scope(row["scope_key"])
    evidence = _evidence_for(conn, row["fact_id"])
    return {
        "fact_id": row["fact_id"],
        "lineage_id": row["lineage_id"],
        "project_id": row["project_id"],
        "subject_id": row["subject_id"],
        "subject_label": row["subject_label"],
        "subject_type": row["subject_type"],
        "predicate": row["predicate"],
        "predicate_label": row["predicate"].replace("_", " "),
        "object_label": obj,
        "object_entity_id": row["object_entity_id"],
        "object_kind": row["object_kind"],
        "object_type": row["object_type"],
        "scope": scope,
        "scope_key": row["scope_key"],
        "statement": row["statement"],
        "confidence": float(row["confidence"]),
        "authority": float(row["source_authority"]),
        "status": row["status"],
        "contested": row["status"] == "contested",
        "valid_from": row["valid_from"],
        "valid_to": row["valid_to"],
        "recorded_at": row["recorded_at"],
        "superseded_at": row["superseded_at"],
        "supersedes_fact_id": row["supersedes_fact_id"],
        "superseded_by_fact_id": row["superseded_by_fact_id"],
        "conflict_id": row["conflict_id"],
        "version": int(row["version"]),
        "evidence_status": row["evidence_status"],
        "evidence_count": int(row["evidence_count"]),
        "evidence": evidence,
        "sources": [item["source_uri"] for item in evidence],
        "source_kinds": sorted({item["source_kind"] for item in evidence}),
    }


def get_fact(conn: sqlite3.Connection, fact_id: str) -> dict[str, Any] | None:
    row = conn.execute(FACT_SQL + " WHERE f.fact_id=?", (fact_id,)).fetchone()
    return row_to_view(conn, row) if row else None


def _env_matches(view: dict[str, Any], env: str | None) -> bool:
    if not env:
        return True
    value = (view.get("scope") or {}).get("env", "").lower()
    return value == env.lower()


def list_facts(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    statuses: Iterable[str] | None = None,
    subject: str | None = None,
    predicate: str | None = None,
    env: str | None = None,
) -> list[dict[str, Any]]:
    clauses = ["f.project_id=?"]
    params: list[Any] = [project_id]
    if statuses:
        placeholders = ",".join("?" for _ in statuses)
        clauses.append(f"f.status IN ({placeholders})")
        params.extend(statuses)
    if subject:
        clauses.append("(lower(se.label)=lower(?) OR se.norm_label=?)")
        params.extend([subject, norm_label(subject)])
    if predicate:
        clauses.append("f.predicate=?")
        params.append(predicate)
    rows = conn.execute(
        FACT_SQL + " WHERE " + " AND ".join(clauses) + " ORDER BY f.valid_from, f.recorded_at",
        params,
    ).fetchall()
    views = [row_to_view(conn, row) for row in rows]
    return [view for view in views if _env_matches(view, env)]


def current_facts(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    subject: str | None = None,
    predicate: str | None = None,
    env: str | None = None,
    include_contested: bool = True,
    include_historical: bool = False,
) -> list[dict[str, Any]]:
    statuses = list(ACTIVE_STATUSES)
    if include_historical:
        statuses += ["superseded", "retracted", "expired"]
    elif not include_contested:
        statuses = [s for s in statuses if s != "contested"]
    return list_facts(conn, project_id, statuses, subject, predicate, env)


def as_of_facts(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    as_of: str | None = None,
    subject: str | None = None,
    predicate: str | None = None,
    env: str | None = None,
    include_contested: bool = True,
) -> list[dict[str, Any]]:
    """Facts whose valid interval contains ``as_of`` (world time)."""

    if not as_of:
        raise ValueError("as_of is required")
    point = to_date_str(as_of)
    clauses = [
        "f.project_id=?",
        "f.valid_from <= ?",
        "(f.valid_to IS NULL OR f.valid_to > ?)",
        "f.status <> 'retracted'",
    ]
    params: list[Any] = [project_id, point, point]
    if not include_contested:
        clauses.append("f.status <> 'contested'")
    if subject:
        clauses.append("(lower(se.label)=lower(?) OR se.norm_label=?)")
        params.extend([subject, norm_label(subject)])
    if predicate:
        clauses.append("f.predicate=?")
        params.append(predicate)
    rows = conn.execute(
        FACT_SQL + " WHERE " + " AND ".join(clauses) + " ORDER BY f.valid_from, f.recorded_at",
        params,
    ).fetchall()
    views = [row_to_view(conn, row) for row in rows]
    return [view for view in views if _env_matches(view, env)]


def status_as_known(conn: sqlite3.Connection, fact_id: str, as_known_ts: str, fallback: str) -> str:
    row = conn.execute(
        "SELECT status FROM fact_status_history WHERE fact_id=? AND effective_at<=? "
        "ORDER BY effective_at DESC, rowid DESC LIMIT 1",
        (fact_id, as_known_ts),
    ).fetchone()
    return row["status"] if row else fallback


def _initial_valid_to(conn: sqlite3.Connection, fact_id: str) -> str | None:
    row = conn.execute(
        "SELECT payload_json FROM events "
        "WHERE aggregate_type='fact' AND aggregate_id=? AND event_type IN ('FACT_ASSERTED','FACT_CONTESTED') "
        "ORDER BY seq ASC LIMIT 1",
        (fact_id,),
    ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except (TypeError, json.JSONDecodeError):
        return None
    return payload.get("valid_to")


def as_known_facts(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    as_known: str | None = None,
    as_of: str | None = None,
    subject: str | None = None,
    predicate: str | None = None,
    env: str | None = None,
    include_contested: bool = True,
) -> list[dict[str, Any]]:
    """Facts MemoryMesh believed by ``as_known`` (transaction time)."""

    if not as_known:
        raise ValueError("as_known is required")
    known_ts = as_known if len(str(as_known)) > 10 else f"{to_date_str(as_known)}T23:59:59.999999Z"
    as_of_point = to_date_str(as_of) if as_of else None
    clauses = ["f.project_id=?", "f.recorded_at <= ?"]
    params: list[Any] = [project_id, known_ts]
    if subject:
        clauses.append("(lower(se.label)=lower(?) OR se.norm_label=?)")
        params.extend([subject, norm_label(subject)])
    if predicate:
        clauses.append("f.predicate=?")
        params.append(predicate)
    rows = conn.execute(
        FACT_SQL + " WHERE " + " AND ".join(clauses) + " ORDER BY f.valid_from, f.recorded_at",
        params,
    ).fetchall()
    views: list[dict[str, Any]] = []
    for row in rows:
        view = row_to_view(conn, row)
        believed = status_as_known(conn, row["fact_id"], known_ts, row["status"])
        if believed in {"retracted", "superseded"}:
            continue
        if believed == "contested" and not include_contested:
            continue
        if row["superseded_at"] and row["superseded_at"] > known_ts:
            # Supersession occurred after K, so restore the valid_to known at K.
            view["valid_to"] = _initial_valid_to(conn, row["fact_id"])
            view["superseded_at"] = None
            view["superseded_by_fact_id"] = None
        if believed != "contested":
            view["conflict_id"] = None
        if as_of_point and not in_interval(as_of_point, view["valid_from"], view["valid_to"]):
            continue
        view["status_as_known"] = believed
        view["status"] = believed
        view["contested"] = believed == "contested"
        views.append(view)
    return [view for view in views if _env_matches(view, env)]


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _matched_entities(conn: sqlite3.Connection, project_id: str, question: str) -> list[dict[str, Any]]:
    q_tokens = set(tokenize(question))
    q_norm = question.lower()
    rows = conn.execute(
        "SELECT entity_id, label, norm_label, entity_type FROM entities WHERE project_id=?",
        (project_id,),
    ).fetchall()
    matched: list[dict[str, Any]] = []
    for row in rows:
        label_tokens = set(tokenize(row["label"]))
        if label_tokens and label_tokens <= q_tokens:
            matched.append(dict(row))
            continue
        if len(row["norm_label"]) >= 4 and fuzz.partial_ratio(row["norm_label"], q_norm) >= 88:
            matched.append(dict(row))
    return matched


def _detect_env(question: str, explicit: str | None = None) -> str | None:
    if explicit:
        return explicit.lower()
    for token in tokenize(question):
        if token in ENV_WORDS:
            return ENV_WORDS[token]
    return None


def _search_views(
    conn: sqlite3.Connection,
    project_id: str,
    question: str,
    as_of: str | None,
    as_known: str | None,
    env: str | None,
    include_contested: bool,
) -> tuple[list[dict[str, Any]], str, list[dict[str, Any]]]:
    if as_known:
        views = as_known_facts(conn, project_id, as_known, as_of, include_contested=include_contested)
        mode = f"As known on {to_date_str(as_known)}" + (f", valid on {to_date_str(as_of)}" if as_of else "")
    elif as_of:
        views = as_of_facts(conn, project_id, as_of, include_contested=include_contested)
        mode = f"As of {to_date_str(as_of)}"
    else:
        views = current_facts(conn, project_id, include_contested=include_contested)
        mode = "Current belief"

    if env:
        views = [view for view in views if _env_matches(view, env)]
    matched = _matched_entities(conn, project_id, question)
    matched_ids = {row["entity_id"] for row in matched}
    # Environment words are handled as an explicit scope filter, not as lexical
    # matches. Otherwise "production" would match every production fact.
    q_tokens = {token for token in tokenize(question) if token not in ENV_WORDS}
    policies = load_policies()
    default_policy = policies.get("defaults", policy_defaults())
    total_weight = sum(len(token) for token in q_tokens) or 1

    ranked: list[dict[str, Any]] = []
    for view in views:
        text = " ".join(
            [
                view["statement"],
                view["subject_label"],
                view["predicate"],
                str(view["object_label"]),
                " ".join(view["scope"].values()),
                " ".join(item.get("excerpt") or "" for item in view["evidence"]),
            ]
        )
        fact_tokens = {token for token in tokenize(text) if token not in ENV_WORDS}
        overlap = q_tokens & fact_tokens
        relevance = sum(len(token) for token in overlap) / total_weight
        entity_bonus = 1.0 if (
            view["subject_id"] in matched_ids or view["object_entity_id"] in matched_ids
        ) else 0.0
        if relevance == 0 and entity_bonus == 0:
            continue
        config = predicate_config(view["predicate"], policies)
        recency = recency_score(view, config, default_policy)
        corroboration = min(1.0, view["evidence_count"] / 3.0)
        scope_fit = 1.0 if env and _env_matches(view, env) else 0.0
        total = (
            0.50 * relevance
            + 0.15 * view["confidence"]
            + 0.10 * view["authority"]
            + 0.10 * recency
            + 0.05 * corroboration
            + 0.05 * entity_bonus
            + 0.05 * scope_fit
        )
        enriched = dict(view)
        enriched["score"] = round(total, 4)
        enriched["score_parts"] = {
            "relevance": round(relevance, 4),
            "confidence": round(view["confidence"], 4),
            "authority": round(view["authority"], 4),
            "recency": round(recency, 4),
            "corroboration": round(corroboration, 4),
            "entity_match": entity_bonus,
            "scope_fit": scope_fit,
        }
        enriched["matched_tokens"] = sorted(overlap)
        ranked.append(enriched)

    ranked.sort(key=lambda item: (item["score"], item["confidence"], item["fact_id"]), reverse=True)
    return ranked, mode, matched


def _render_answer(
    question: str,
    ranked: list[dict[str, Any]],
    mode: str,
    env: str | None,
) -> str:
    if not ranked:
        return (
            "No supported facts match that question. MemoryMesh only answers from recorded "
            "facts with evidence; it does not fill gaps from assumptions."
        )
    top = ranked[:6]
    scope_note = f" (scope: {env})" if env else ""
    lines = [f"**{mode}{scope_note}**", ""]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for fact in top:
        groups.setdefault((fact["subject_label"], fact["predicate"]), []).append(fact)
    for (subject, predicate), facts in groups.items():
        for fact in facts:
            status = f" — **{fact['status'].upper()}**" if fact["status"] in {"contested", "superseded", "retracted", "expired"} else ""
            source = fact["sources"][0] if fact["sources"] else "no source"
            lines.append(
                f"- **{subject}** {predicate.replace('_', ' ')} **{fact['object_label']}**"
                f" `[{fact['fact_id']}]`{status}  \n"
                f"  confidence {fact['confidence']:.2f} · source `{source}`"
            )
    contested = [fact for fact in top if fact["status"] == "contested"]
    if contested:
        lines += [
            "",
            "> Two or more sources disagree. The contested claims are preserved and visible "
            "for review; MemoryMesh has not silently chosen a winner.",
        ]
    lines += ["", "Every statement above is backed by the cited fact and its source evidence."]
    return "\n".join(lines)


def search(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    question: str = "",
    as_of: str | None = None,
    as_known: str | None = None,
    scope: str | None = None,
    include_contested: bool = True,
    limit: int = 8,
) -> dict[str, Any]:
    """Context-aware, temporal retrieval with provenance."""

    question = (question or "").strip()
    env = _detect_env(question, scope)
    if not question:
        return {
            "question": question,
            "mode": "Current belief",
            "answer": "Enter a question about the engineering project.",
            "facts": [],
            "matched_entities": [],
            "filters": {"env": env, "as_of": as_of, "as_known": as_known},
            "suggestions": _suggestions(conn, project_id),
        }

    ranked, mode, matched = _search_views(
        conn, project_id, question, as_of, as_known, env, include_contested
    )
    ranked = ranked[:limit]
    answer = _render_answer(question, ranked, mode, env)
    suggestions = _suggestions(conn, project_id) if not ranked else []
    return {
        "question": question,
        "mode": mode,
        "answer": answer,
        "facts": ranked,
        "matched_entities": matched,
        "filters": {
            "env": env,
            "as_of": to_date_str(as_of) if as_of else None,
            "as_known": to_date_str(as_known) if as_known else None,
            "include_contested": include_contested,
        },
        "suggestions": suggestions,
    }


def _suggestions(conn: sqlite3.Connection, project_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT se.label, f.predicate FROM facts f "
        "JOIN entities se ON se.entity_id=f.subject_id "
        "WHERE f.project_id=? AND f.status IN ('asserted','confirmed','contested') "
        "ORDER BY se.label, f.predicate LIMIT 8",
        (project_id,),
    ).fetchall()
    return [f"{row['label']} · {row['predicate'].replace('_', ' ')}" for row in rows]


# ---------------------------------------------------------------------------
# Timeline, conflicts, stats, audit
# ---------------------------------------------------------------------------


def timeline(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    entity: str | None = None,
    start: str | None = None,
    end: str | None = None,
    axis: str = "valid",
) -> list[dict[str, Any]]:
    clauses = ["f.project_id=?"]
    params: list[Any] = [project_id]
    if entity:
        clauses.append("(lower(se.label)=lower(?) OR se.norm_label=?)")
        params.extend([entity, norm_label(entity)])
    if axis == "transaction":
        if start:
            clauses.append("f.recorded_at >= ?")
            params.append(to_timestamp_str(start))
        if end:
            clauses.append("f.recorded_at < ?")
            params.append(to_timestamp_str(end))
        order = " ORDER BY f.recorded_at, f.valid_from"
    else:
        if start:
            clauses.append("(f.valid_to IS NULL OR f.valid_to > ?)")
            params.append(to_date_str(start))
        if end:
            clauses.append("f.valid_from < ?")
            params.append(to_date_str(end))
        order = " ORDER BY f.valid_from, f.recorded_at"
    rows = conn.execute(
        FACT_SQL + " WHERE " + " AND ".join(clauses) + order,
        params,
    ).fetchall()
    return [row_to_view(conn, row) for row in rows]


def conflict_events(conn: sqlite3.Connection, conflict_id: str) -> list[dict[str, Any]]:
    """Append-only decision and lifecycle audit events for one conflict."""

    rows = conn.execute(
        "SELECT * FROM events WHERE aggregate_type='conflict' AND aggregate_id=? ORDER BY seq ASC",
        (conflict_id,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            payload = {}
        out.append(
            {
                "seq": row["seq"],
                "event_id": row["event_id"],
                "event_type": row["event_type"],
                "actor": row["actor"],
                "recorded_at": row["recorded_at"],
                "payload": payload,
                "hash": row["hash"],
            }
        )
    return out


def list_conflicts(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    status: str | None = "open",
) -> list[dict[str, Any]]:
    clauses = ["c.project_id=?"]
    params: list[Any] = [project_id]
    if status:
        clauses.append("c.status=?")
        params.append(status)
    rows = conn.execute(
        "SELECT c.*, se.label AS subject_label FROM conflicts c "
        "JOIN entities se ON se.entity_id=c.subject_id "
        "WHERE " + " AND ".join(clauses) + " ORDER BY c.opened_at DESC",
        params,
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            attributes = json.loads(row["attributes_json"] or "{}")
        except json.JSONDecodeError:
            attributes = {}
        suggestion = attributes.get("suggestion") or {}
        component_map = {
            item.get("fact_id"): item for item in suggestion.get("scores", []) if item.get("fact_id")
        }
        recommended_id = suggestion.get("winner_fact_id")

        members = conn.execute(
            "SELECT m.position, m.score, f.*, "
            "se.label AS subject_label, se.entity_type AS subject_type, se.norm_label AS subject_norm, "
            "oe.label AS object_entity_label, oe.entity_type AS object_entity_type, "
            "oe.norm_label AS object_entity_norm, "
            "(SELECT COUNT(*) FROM fact_evidence fe WHERE fe.fact_id=f.fact_id) AS evidence_count "
            "FROM conflict_members m JOIN facts f ON f.fact_id=m.fact_id "
            "JOIN entities se ON se.entity_id=f.subject_id "
            "LEFT JOIN entities oe ON oe.entity_id=f.object_entity_id "
            "WHERE m.conflict_id=? ORDER BY m.score DESC",
            (row["conflict_id"],),
        ).fetchall()
        member_views = []
        for member in members:
            view = row_to_view(conn, member)
            component = component_map.get(view["fact_id"], {})
            view["position"] = member["position"]
            view["arbitration_score"] = (
                member["score"] if member["score"] is not None else component.get("score")
            )
            view["arbitration_components"] = component.get("components")
            view["arbitration_weights"] = component.get("weights")
            view["recommended"] = bool(recommended_id and recommended_id == view["fact_id"])
            member_views.append(view)

        timeline = sorted(
            (
                {
                    "fact_id": member["fact_id"],
                    "object_label": member["object_label"],
                    "status": member["status"],
                    "valid_from": member["valid_from"],
                    "valid_to": member["valid_to"],
                    "recorded_at": member["recorded_at"],
                    "confidence": member["confidence"],
                    "authority": member["authority"],
                    "sources": member["sources"],
                }
                for member in member_views
            ),
            key=lambda item: (item["valid_from"] or "", item["recorded_at"] or ""),
        )
        out.append(
            {
                "conflict_id": row["conflict_id"],
                "subject_label": row["subject_label"],
                "predicate": row["predicate"],
                "predicate_label": row["predicate"].replace("_", " "),
                "scope": parse_scope(row["scope_key"]),
                "severity": row["severity"],
                "status": row["status"],
                "opened_at": row["opened_at"],
                "resolved_at": row["resolved_at"],
                "resolution_method": row["resolution_method"],
                "resolution_rationale": row["resolution_rationale"],
                "winner_fact_id": row["winner_fact_id"],
                "members": member_views,
                "timeline": timeline,
                "suggestion": suggestion,
                "recommendation": suggestion,
                "recommended_fact_id": recommended_id,
                "decision_history": conflict_events(conn, row["conflict_id"]),
                "deferred": attributes.get("deferred"),
                "attributes": attributes,
            }
        )
    return out


def get_conflict(conn: sqlite3.Connection, conflict_id: str) -> dict[str, Any] | None:
    matches = [c for c in list_conflicts(conn, status=None) if c["conflict_id"] == conflict_id]
    return matches[0] if matches else None


def stats(conn: sqlite3.Connection, project_id: str = DEFAULT_PROJECT) -> dict[str, Any]:
    def one(sql: str, params: tuple[Any, ...] = ()) -> int:
        row = conn.execute(sql, params).fetchone()
        return int(row[0]) if row else 0

    counts = {
        "facts_total": one("SELECT COUNT(*) FROM facts WHERE project_id=?", (project_id,)),
        "facts_current": one(
            "SELECT COUNT(*) FROM facts WHERE project_id=? AND status IN ('asserted','confirmed','contested')",
            (project_id,),
        ),
        "facts_historical": one(
            "SELECT COUNT(*) FROM facts WHERE project_id=? AND status IN ('superseded','retracted','expired')",
            (project_id,),
        ),
        "facts_contested": one(
            "SELECT COUNT(*) FROM facts WHERE project_id=? AND status='contested'", (project_id,)
        ),
        "entities": one("SELECT COUNT(*) FROM entities WHERE project_id=?", (project_id,)),
        "evidence": one("SELECT COUNT(*) FROM evidence WHERE project_id=?", (project_id,)),
        "conflicts_open": one(
            "SELECT COUNT(*) FROM conflicts WHERE project_id=? AND status='open'", (project_id,)
        ),
        "conflicts_resolved": one(
            "SELECT COUNT(*) FROM conflicts WHERE project_id=? AND status='resolved'", (project_id,)
        ),
        "events": one("SELECT COUNT(*) FROM events WHERE project_id=?", (project_id,)),
        "ingestions": one("SELECT COUNT(*) FROM ingest_results WHERE project_id=?", (project_id,)),
    }
    row = conn.execute(
        "SELECT last_event_seq FROM projections_meta WHERE project_id=?", (project_id,)
    ).fetchone()
    counts["last_event_seq"] = int(row["last_event_seq"]) if row else 0
    return counts


def recent_ingestions(
    conn: sqlite3.Connection, project_id: str = DEFAULT_PROJECT, limit: int = 25
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM ingest_results WHERE project_id=? ORDER BY recorded_at DESC LIMIT ?",
        (project_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def recent_events(
    conn: sqlite3.Connection, project_id: str = DEFAULT_PROJECT, limit: int = 40
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM events WHERE project_id=? ORDER BY seq DESC LIMIT ?", (project_id, limit)
    ).fetchall()
    out = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            payload = {}
        out.append(
            {
                "seq": row["seq"],
                "event_id": row["event_id"],
                "event_type": row["event_type"],
                "aggregate_type": row["aggregate_type"],
                "aggregate_id": row["aggregate_id"],
                "actor": row["actor"],
                "recorded_at": row["recorded_at"],
                "payload": payload,
                "hash": row["hash"],
                "prev_hash": row["prev_hash"],
            }
        )
    return out


def status_history(conn: sqlite3.Connection, fact_id: str) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT status, effective_at, event_id FROM fact_status_history "
            "WHERE fact_id=? ORDER BY effective_at, rowid",
            (fact_id,),
        ).fetchall()
    ]


def fact_events(conn: sqlite3.Connection, fact_id: str) -> list[dict[str, Any]]:
    events = []
    for row in conn.execute(
        "SELECT * FROM events WHERE aggregate_type='fact' AND aggregate_id=? ORDER BY seq",
        (fact_id,),
    ).fetchall():
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            payload = {}
        events.append(
            {
                "seq": row["seq"],
                "event_type": row["event_type"],
                "recorded_at": row["recorded_at"],
                "actor": row["actor"],
                "payload": payload,
                "hash": row["hash"],
            }
        )
    return events


def related_history(conn: sqlite3.Connection, fact_id: str) -> list[dict[str, Any]]:
    """All versions in the same lineage, context, or conflicts as ``fact_id``."""

    fact = get_fact(conn, fact_id)
    if not fact:
        return []
    seen: dict[str, dict[str, Any]] = {}

    def _add_rows(rows: list[sqlite3.Row]) -> None:
        for row in rows:
            fid = row["fact_id"]
            if fid not in seen:
                seen[fid] = row_to_view(conn, row)

    _add_rows(
        conn.execute(
            FACT_SQL + " WHERE f.project_id=? AND f.lineage_id=? ORDER BY f.version, f.valid_from",
            (fact["project_id"], fact["lineage_id"]),
        ).fetchall()
    )
    _add_rows(
        conn.execute(
            FACT_SQL
            + " WHERE f.project_id=? AND f.subject_id=? AND f.predicate=? AND f.scope_key=? "
            "ORDER BY f.valid_from, f.recorded_at",
            (
                fact["project_id"],
                fact["subject_id"],
                fact["predicate"],
                fact["scope_key"],
            ),
        ).fetchall()
    )
    conflict_peer_rows = conn.execute(
        FACT_SQL
        + " WHERE f.fact_id IN ("
        "SELECT DISTINCT cm2.fact_id FROM conflict_members cm1 "
        "JOIN conflict_members cm2 ON cm2.conflict_id = cm1.conflict_id "
        "WHERE cm1.fact_id=?"
        ") ORDER BY f.valid_from, f.recorded_at",
        (fact_id,),
    ).fetchall()
    conflict_peer_ids = {row["fact_id"] for row in conflict_peer_rows}
    _add_rows(conflict_peer_rows)

    views = sorted(
        seen.values(),
        key=lambda item: (item["valid_from"] or "", item["recorded_at"] or "", item["fact_id"]),
    )
    for item in views:
        if item["fact_id"] == fact_id:
            item["relation_to_fact"] = "selected"
        elif (
            item["fact_id"] in conflict_peer_ids
            and item["object_label"] != fact["object_label"]
        ):
            item["relation_to_fact"] = "competing claim"
        elif item["lineage_id"] == fact["lineage_id"]:
            item["relation_to_fact"] = "same lineage"
        else:
            item["relation_to_fact"] = "same context"
    return views


def conflicts_for_fact(conn: sqlite3.Connection, fact_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT conflict_id FROM conflict_members WHERE fact_id=? ORDER BY conflict_id",
        (fact_id,),
    ).fetchall()
    conflicts: list[dict[str, Any]] = []
    for row in rows:
        conflict = get_conflict(conn, row["conflict_id"])
        if conflict:
            conflicts.append(conflict)
    # A resolved conflict normally clears facts.conflict_id, so the membership
    # table is the durable link back to the arbitration decision.
    conflicts.sort(key=lambda item: (item.get("opened_at") or "", item["conflict_id"]))
    return conflicts


def _event_reason(events: list[dict[str, Any]], event_type: str) -> str | None:
    for event in reversed(events):
        if event["event_type"] == event_type:
            reason = (event.get("payload") or {}).get("reason")
            if reason:
                return str(reason)
    return None


def _decision_for(
    fact: dict[str, Any], conflicts: list[dict[str, Any]], events: list[dict[str, Any]]
) -> dict[str, Any]:
    open_conflict = next((item for item in conflicts if item["status"] == "open"), None)
    chosen = open_conflict
    if chosen is None and conflicts:
        chosen = conflicts[-1]
    if chosen is not None:
        suggestion = chosen.get("suggestion") or {}
        if chosen["status"] == "open":
            if suggestion.get("winner_fact_id") == fact["fact_id"]:
                decision = "Suggested winner — awaiting human review"
            elif suggestion.get("winner_fact_id"):
                decision = "Competing claim — awaiting human review"
            else:
                decision = "Unresolved — awaiting human review"
            reason = suggestion.get("reason") or (
                "Competing claims are preserved until a human reviewer decides."
            )
        elif chosen.get("winner_fact_id") == fact["fact_id"]:
            decision = "Kept as the authoritative claim"
            reason = chosen.get("resolution_rationale") or "A human reviewer kept this claim."
        elif fact["status"] == "retracted":
            decision = "Retracted as the losing claim"
            reason = chosen.get("resolution_rationale") or "A human reviewer selected another claim."
        else:
            decision = f"Conflict {chosen['status']}"
            reason = chosen.get("resolution_rationale") or ""
        return {
            "decision": decision,
            "reason": reason,
            "conflict": chosen,
            "suggestion": suggestion,
            "recommended_fact_id": suggestion.get("winner_fact_id"),
            "resolution_method": chosen.get("resolution_method"),
            "resolved_at": chosen.get("resolved_at"),
        }

    status = fact["status"]
    if status in {"asserted", "confirmed"}:
        decision = "Accepted into current belief"
        reason = "Supported by recorded evidence; no competing claim is open."
    elif status == "superseded":
        decision = "Superseded by a later claim"
        reason = _event_reason(events, "FACT_SUPERSEDED") or (
            "A later claim replaced this value from its valid-from date."
        )
    elif status == "retracted":
        decision = "Retracted"
        reason = _event_reason(events, "FACT_RETRACTED") or (
            "A reviewer removed this claim from belief; it remains in the audit history."
        )
    elif status == "expired":
        decision = "Expired"
        reason = "The validity window ended without a replacement claim."
    elif status == "contested":
        decision = "Contested — awaiting human review"
        reason = "Another source disagrees; both claims remain visible."
    else:
        decision = status
        reason = "Recorded claim."
    return {
        "decision": decision,
        "reason": reason,
        "conflict": None,
        "suggestion": None,
        "recommended_fact_id": None,
        "resolution_method": None,
        "resolved_at": None,
    }


def fact_provenance(conn: sqlite3.Connection, fact_id: str) -> dict[str, Any] | None:
    """Everything needed to trace a fact from source to current belief."""

    fact = get_fact(conn, fact_id)
    if not fact:
        return None
    events = fact_events(conn, fact_id)
    conflicts = conflicts_for_fact(conn, fact_id)
    decision = _decision_for(fact, conflicts, events)
    sources = []
    for item in fact["evidence"]:
        sources.append(
            {
                "evidence_id": item.get("evidence_id"),
                "source_kind": item.get("source_kind"),
                "source_uri": item.get("source_uri"),
                "source_location": item.get("source_location"),
                "source_date": item.get("source_date") or None,
                "captured_at": item.get("captured_at"),
                "content_hash": item.get("content_hash"),
                "excerpt": item.get("excerpt"),
                "trust_level": item.get("trust_level"),
                "actor": item.get("actor"),
                "extractor": item.get("extractor"),
                "role": item.get("role"),
                "metadata": item.get("metadata") or {},
            }
        )
    explicit_dates = [item["source_date"] for item in sources if item["source_date"]]
    supersedes = get_fact(conn, fact["supersedes_fact_id"]) if fact["supersedes_fact_id"] else None
    superseded_by = (
        get_fact(conn, fact["superseded_by_fact_id"]) if fact["superseded_by_fact_id"] else None
    )
    conflict_history = [
        ev
        for conflict in conflicts
        for ev in (conflict.get("decision_history") or [])
    ]
    conflict_history.sort(key=lambda item: int(item.get("seq") or 0))
    return {
        "fact": fact,
        "sources": sources,
        "source_date": min(explicit_dates) if explicit_dates else None,
        "recorded_at": fact["recorded_at"],
        "recorded_date": (fact["recorded_at"] or "")[:10] or None,
        "extracted_claim": fact["statement"],
        "context": {
            "subject": fact["subject_label"],
            "predicate": fact["predicate_label"],
            "object": fact["object_label"],
            "scope": fact["scope"],
        },
        "arbitration": decision,
        "conflicts": conflicts,
        "conflict_history": conflict_history,
        "related_history": related_history(conn, fact_id),
        "supersedes": supersedes,
        "superseded_by": superseded_by,
        "status_history": status_history(conn, fact_id),
        "events": events,
    }


def entity_provenance(
    conn: sqlite3.Connection,
    project_id: str,
    entity_id: str,
) -> dict[str, Any] | None:
    """Complete provenance, connected claims, evidence, and history for one entity."""

    row = conn.execute(
        "SELECT * FROM entities WHERE project_id=? AND entity_id=?",
        (project_id, entity_id),
    ).fetchone()
    if not row:
        return None
    alias_rows = conn.execute(
        "SELECT alias, source, created_at FROM entity_aliases WHERE project_id=? AND entity_id=? ORDER BY created_at",
        (project_id, entity_id),
    ).fetchall()
    fact_rows = conn.execute(
        FACT_SQL
        + " WHERE f.project_id=? AND (f.subject_id=? OR f.object_entity_id=?) "
        "ORDER BY f.valid_from, f.recorded_at",
        (project_id, entity_id, entity_id),
    ).fetchall()
    facts = [row_to_view(conn, r) for r in fact_rows]
    current = [f for f in facts if f["status"] in ACTIVE_STATUSES]
    historical = [f for f in facts if f["status"] in HISTORICAL_STATUSES]

    evidence_map: dict[str, dict[str, Any]] = {}
    for fact in facts:
        for item in fact.get("evidence", []):
            ev_id = item.get("evidence_id") or f"{item.get('source_uri')}|{item.get('source_location')}"
            if ev_id not in evidence_map:
                evidence_map[ev_id] = item

    conflict_ids: list[str] = []
    seen_conflicts: set[str] = set()
    for fact in facts:
        for c in conflicts_for_fact(conn, fact["fact_id"]):
            if c["conflict_id"] not in seen_conflicts:
                seen_conflicts.add(c["conflict_id"])
                conflict_ids.append(c["conflict_id"])
    conflicts = [c for cid in conflict_ids if (c := get_conflict(conn, cid)) is not None]

    event_rows = conn.execute(
        "SELECT * FROM events WHERE project_id=? AND ("
        "(aggregate_type='entity' AND aggregate_id=?) OR "
        "(aggregate_type='fact' AND aggregate_id IN ("
        "SELECT fact_id FROM facts WHERE project_id=? AND (subject_id=? OR object_entity_id=?)"
        "))) ORDER BY seq ASC",
        (project_id, entity_id, project_id, entity_id, entity_id),
    ).fetchall()
    events = []
    for er in event_rows:
        try:
            payload = json.loads(er["payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            payload = {}
        events.append(
            {
                "seq": er["seq"],
                "event_type": er["event_type"],
                "aggregate_type": er["aggregate_type"],
                "aggregate_id": er["aggregate_id"],
                "actor": er["actor"],
                "recorded_at": er["recorded_at"],
                "payload": payload,
                "hash": er["hash"],
            }
        )

    return {
        "entity": {
            "entity_id": row["entity_id"],
            "label": row["label"],
            "entity_type": row["entity_type"],
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "aliases": [dict(ar) for ar in alias_rows],
        },
        "facts": facts,
        "current_facts": current,
        "historical_facts": historical,
        "evidence": list(evidence_map.values()),
        "conflicts": conflicts,
        "events": events,
    }


def explain(conn: sqlite3.Connection, fact_id: str) -> dict[str, Any] | None:
    """Backwards-compatible explanation payload with provenance extensions."""

    provenance = fact_provenance(conn, fact_id)
    if not provenance:
        return None
    return {
        "fact": provenance["fact"],
        "status_history": provenance["status_history"],
        "events": provenance["events"],
        "conflict": provenance["arbitration"]["conflict"],
        "conflicts": provenance["conflicts"],
        "arbitration": provenance["arbitration"],
        "supersedes": provenance["supersedes"],
        "superseded_by": provenance["superseded_by"],
        "related_history": provenance["related_history"],
        "sources": provenance["sources"],
    }
