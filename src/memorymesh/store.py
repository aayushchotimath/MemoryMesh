"""Core write path: entities, evidence, facts, conflicts, and resolution."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable

from rapidfuzz import fuzz, process

from . import ACTIVE_STATUSES
from .arbitration import decide
from .clock import intervals_overlap, to_timestamp_str, utcnow_iso
from .db import ensure_project
from .events import append_event
from .ids import (
    content_hash,
    entity_id,
    evidence_id,
    fingerprint,
    idempotency_key,
    new_id,
    norm_label,
    scope_key,
)
from .models import CandidateFact, EvidenceIn, IngestResult, ResolveResult
from .policy import load_policies, predicate_config

CORE_PREDICATES = {"uses_runtime", "uses_cache", "uses_database", "owned_by", "status"}
STRUCTURAL_ENTITY_TYPES = {
    "repository",
    "package",
    "directory",
    "file",
    "module",
    "class",
    "function",
    "method",
    "dependency",
    "configuration",
    "api_endpoint",
    "documentation",
    "commit",
}


# ---------------------------------------------------------------------------
# Entities and evidence
# ---------------------------------------------------------------------------


def ensure_entity(
    conn: sqlite3.Connection,
    project_id: str,
    label: str,
    entity_type: str,
    actor: str,
    created: list[str] | None = None,
) -> str:
    norm = norm_label(label)
    if entity_type in STRUCTURAL_ENTITY_TYPES:
        row = conn.execute(
            "SELECT entity_id FROM entities WHERE project_id=? AND entity_type=? AND norm_label=? LIMIT 1",
            (project_id, entity_type, norm),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM entities WHERE project_id=? AND norm_label=? ORDER BY created_at LIMIT 1",
            (project_id, norm),
        ).fetchone()
    if row:
        return row["entity_id"]

    alias = conn.execute(
        "SELECT e.* FROM entity_aliases a JOIN entities e ON e.entity_id=a.entity_id "
        "WHERE a.project_id=? AND a.norm_alias=?",
        (project_id, norm),
    ).fetchone()
    if alias and entity_type not in STRUCTURAL_ENTITY_TYPES:
        return alias["entity_id"]

    # Conservative fuzzy merge: only for conceptual/service entities, never code symbols or files.
    candidates = (
        []
        if entity_type in STRUCTURAL_ENTITY_TYPES
        else conn.execute(
            "SELECT entity_id, label, norm_label FROM entities WHERE project_id=? AND entity_type=?",
            (project_id, entity_type),
        ).fetchall()
    )
    if candidates:
        match = process.extractOne(
            norm,
            [row["norm_label"] for row in candidates],
            scorer=fuzz.ratio,
            score_cutoff=95.0,
        )
        if match:
            matched = candidates[match[2]]
            conn.execute(
                "INSERT OR IGNORE INTO entity_aliases"
                "(alias_id, project_id, entity_id, alias, norm_alias, source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id("als"),
                    project_id,
                    matched["entity_id"],
                    label,
                    norm,
                    "fuzzy",
                    utcnow_iso(),
                ),
            )
            append_event(
                conn,
                project_id,
                "ENTITY_ALIASED",
                "entity",
                matched["entity_id"],
                actor,
                {"alias": label, "reason": "conservative fuzzy match", "score": round(match[1], 2)},
            )
            return matched["entity_id"]

    eid = entity_id(project_id, entity_type, label)
    now = utcnow_iso()
    try:
        conn.execute(
            "INSERT INTO entities(entity_id, project_id, entity_type, label, norm_label, "
            "status, created_at, updated_at, attributes_json) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, '{}')",
            (eid, project_id, entity_type, label.strip(), norm, now, now),
        )
        append_event(
            conn,
            project_id,
            "ENTITY_CREATED",
            "entity",
            eid,
            actor,
            {"label": label, "entity_type": entity_type},
        )
        if created is not None:
            created.append(eid)
    except sqlite3.IntegrityError:
        existing = conn.execute(
            "SELECT entity_id FROM entities WHERE project_id=? AND entity_type=? AND norm_label=?",
            (project_id, entity_type, norm),
        ).fetchone()
        if existing:
            return existing["entity_id"]
        raise
    return eid


def _ensure_evidence(
    conn: sqlite3.Connection,
    project_id: str,
    evidence: EvidenceIn,
    recorded_at: str,
    actor: str,
) -> tuple[str, str, str]:
    digest = evidence.content_hash or content_hash(
        (evidence.excerpt or f"{evidence.source_uri}|{evidence.source_location or ''}")
    )
    ev_id = evidence_id(project_id, evidence.source_uri, evidence.source_location, digest)
    captured = evidence.captured_at or recorded_at
    meta = dict(evidence.metadata)
    if evidence.source_date:
        meta["source_date"] = evidence.source_date
    conn.execute(
        "INSERT OR IGNORE INTO evidence(evidence_id, project_id, source_kind, source_uri, "
        "source_location, content_hash, excerpt, captured_at, actor, extractor, trust_level, metadata_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ev_id,
            project_id,
            evidence.source_kind,
            evidence.source_uri,
            evidence.source_location,
            digest,
            evidence.excerpt,
            to_timestamp_str(captured),
            evidence.actor or actor,
            evidence.extractor,
            evidence.trust_level,
            json.dumps(meta, sort_keys=True),
        ),
    )
    row = conn.execute("SELECT * FROM evidence WHERE evidence_id=?", (ev_id,)).fetchone()
    return ev_id, row["content_hash"], row["trust_level"]


def _link_evidence(conn: sqlite3.Connection, fact_id: str, ev_id: str, role: str = "supports") -> bool:
    before = conn.total_changes
    conn.execute(
        "INSERT OR IGNORE INTO fact_evidence(fact_id, evidence_id, role, weight) VALUES (?, ?, ?, 1.0)",
        (fact_id, ev_id, role),
    )
    return conn.total_changes > before


def _evidence_count(conn: sqlite3.Connection, fact_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM fact_evidence WHERE fact_id=? AND role='supports'",
        (fact_id,),
    ).fetchone()
    return int(row["n"])


# ---------------------------------------------------------------------------
# Fact insertion and status transitions
# ---------------------------------------------------------------------------


def _status_history(
    conn: sqlite3.Connection,
    fact_id: str,
    status: str,
    effective_at: str,
    event_id: str,
) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO fact_status_history(fact_id, status, effective_at, event_id) "
        "VALUES (?, ?, ?, ?)",
        (fact_id, status, effective_at, event_id),
    )


def _insert_fact(
    conn: sqlite3.Connection,
    project_id: str,
    candidate: CandidateFact,
    subject_id: str,
    object_entity_id: str | None,
    recorded_at: str,
    actor: str,
    status: str = "asserted",
    supersedes: sqlite3.Row | None = None,
) -> str:
    fact_id = new_id("fact")
    lineage = supersedes["lineage_id"] if supersedes else fact_id
    version = int(supersedes["version"]) + 1 if supersedes else 1
    statement = candidate.display_statement()
    conn.execute(
        "INSERT INTO facts(fact_id, lineage_id, project_id, subject_id, predicate, scope_key, "
        "polarity, object_kind, object_entity_id, object_literal, object_type, object_json, "
        "statement, confidence, source_authority, status, valid_from, valid_to, valid_precision, "
        "recorded_at, superseded_at, supersedes_fact_id, superseded_by_fact_id, version, "
        "conflict_id, evidence_status, attributes_json) "
        "VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 'day', ?, NULL, ?, NULL, ?, "
        "NULL, 'supported', '{}')",
        (
            fact_id,
            lineage,
            project_id,
            subject_id,
            candidate.predicate,
            scope_key(candidate.scope),
            candidate.object_kind,
            object_entity_id,
            candidate.object if candidate.object_kind == "literal" else None,
            candidate.object_type,
            statement,
            candidate.confidence,
            candidate.authority,
            status,
            candidate.valid_from,
            candidate.valid_to,
            recorded_at,
            supersedes["fact_id"] if supersedes else None,
            version,
        ),
    )
    event_type = "FACT_CONTESTED" if status == "contested" else "FACT_ASSERTED"
    event = append_event(
        conn,
        project_id,
        event_type,
        "fact",
        fact_id,
        actor,
        {
            "subject": candidate.subject,
            "predicate": candidate.predicate,
            "object": candidate.object,
            "scope": candidate.scope,
            "valid_from": candidate.valid_from,
            "valid_to": candidate.valid_to,
            "confidence": candidate.confidence,
            "status": status,
            "statement": statement,
        },
        recorded_at=recorded_at,
    )
    _status_history(conn, fact_id, status, recorded_at, event["event_id"])
    return fact_id


def _set_status(
    conn: sqlite3.Connection,
    project_id: str,
    fact_id: str,
    status: str,
    recorded_at: str,
    actor: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> None:
    event = append_event(
        conn,
        project_id,
        event_type,
        "fact",
        fact_id,
        actor,
        payload or {"status": status},
        recorded_at=recorded_at,
    )
    _status_history(conn, fact_id, status, recorded_at, event["event_id"])


def _supersede(
    conn: sqlite3.Connection,
    project_id: str,
    old: sqlite3.Row,
    new_fact_id: str,
    valid_to: str,
    recorded_at: str,
    actor: str,
) -> None:
    conn.execute(
        "UPDATE facts SET status='superseded', valid_to=?, superseded_at=?, superseded_by_fact_id=? "
        "WHERE fact_id=?",
        (valid_to, recorded_at, new_fact_id, old["fact_id"]),
    )
    _set_status(
        conn,
        project_id,
        old["fact_id"],
        "superseded",
        recorded_at,
        actor,
        "FACT_SUPERSEDED",
        {
            "superseded_by": new_fact_id,
            "valid_to": valid_to,
            "reason": "explicit change recorded with a later valid-from date",
        },
    )


# ---------------------------------------------------------------------------
# Peer detection
# ---------------------------------------------------------------------------


def _active_peers(
    conn: sqlite3.Connection,
    project_id: str,
    subject_id: str,
    predicate: str,
    scope: str,
    valid_from: str,
    valid_to: str | None,
) -> list[sqlite3.Row]:
    rows = conn.execute(
        "SELECT * FROM facts WHERE project_id=? AND subject_id=? AND predicate=? AND scope_key=? "
        "AND status IN ('asserted','confirmed','contested')",
        (project_id, subject_id, predicate, scope),
    ).fetchall()
    return [
        row
        for row in rows
        if intervals_overlap(valid_from, valid_to, row["valid_from"], row["valid_to"])
    ]


def _same_value(row: sqlite3.Row, object_entity_id: str | None, object_literal: str | None) -> bool:
    if object_entity_id is not None:
        return row["object_entity_id"] == object_entity_id
    return norm_label(row["object_literal"] or "") == norm_label(object_literal or "")


def _has_other_active(
    conn: sqlite3.Connection,
    project_id: str,
    predicate: str,
    exclude_fact_id: str | None = None,
) -> bool:
    sql = (
        "SELECT 1 FROM facts WHERE project_id=? AND predicate=? "
        "AND status IN ('asserted','confirmed','contested')"
    )
    params: list[Any] = [project_id, predicate]
    if exclude_fact_id:
        sql += " AND fact_id<>?"
        params.append(exclude_fact_id)
    row = conn.execute(sql + " LIMIT 1", params).fetchone()
    return row is not None


def _effective_change(candidate: CandidateFact) -> str:
    if candidate.change in ("assert", "supersede"):
        return candidate.change
    text = f"{candidate.display_statement()} {candidate.statement or ''}".lower()
    markers = ("migrated", "migrat", "switched", "switch to", "upgraded", "replaced", "moved to", "now uses")
    return "supersede" if any(marker in text for marker in markers) else "assert"


# ---------------------------------------------------------------------------
# Conflicts
# ---------------------------------------------------------------------------


def _severity(predicate: str, scope: str, facts: Iterable[sqlite3.Row]) -> str:
    facts = list(facts)
    env = "production" in scope.lower()
    avg = sum(float(row["confidence"]) for row in facts) / max(1, len(facts))
    if predicate in CORE_PREDICATES and env and avg >= 0.55:
        return "high"
    if predicate in CORE_PREDICATES or avg >= 0.7:
        return "medium"
    return "low"


def _suggest_for_conflict(
    conn: sqlite3.Connection,
    conflict_id: str,
    predicate: str,
    scope: str,
) -> dict[str, Any]:
    policies = load_policies()
    config = predicate_config(predicate, policies)
    rows = conn.execute(
        "SELECT f.*, (SELECT COUNT(*) FROM fact_evidence fe WHERE fe.fact_id=f.fact_id) AS evidence_count "
        "FROM conflict_members m JOIN facts f ON f.fact_id=m.fact_id WHERE m.conflict_id=?",
        (conflict_id,),
    ).fetchall()
    facts = [dict(row) for row in rows]
    decision = decide(facts, config, policies.get("defaults", {}))
    conn.execute(
        "UPDATE conflicts SET attributes_json=? WHERE conflict_id=?",
        (json.dumps({"suggestion": decision}, sort_keys=True), conflict_id),
    )
    for item in decision.get("scores", []):
        conn.execute(
            "UPDATE conflict_members SET score=? WHERE conflict_id=? AND fact_id=?",
            (item["score"], conflict_id, item["fact_id"]),
        )
    return decision


def _merge_open_conflict(
    conn: sqlite3.Connection,
    project_id: str,
    target_id: str,
    source_id: str,
    recorded_at: str,
    actor: str,
) -> None:
    """Fold a stray open conflict into the canonical one for the same key."""

    members = conn.execute(
        "SELECT fact_id, score FROM conflict_members WHERE conflict_id=?", (source_id,)
    ).fetchall()
    merged: list[str] = []
    for member in members:
        conn.execute(
            "INSERT OR REPLACE INTO conflict_members(conflict_id, fact_id, position, score) "
            "VALUES (?, ?, 'contender', ?)",
            (target_id, member["fact_id"], member["score"]),
        )
        conn.execute(
            "UPDATE facts SET conflict_id=? WHERE fact_id=? AND conflict_id=?",
            (target_id, member["fact_id"], source_id),
        )
        merged.append(member["fact_id"])
    conn.execute(
        "UPDATE conflicts SET status='dismissed', resolved_at=?, resolution_method='policy', "
        "resolution_rationale=? WHERE conflict_id=?",
        (recorded_at, f"Merged into {target_id} after a new conflicting claim.", source_id),
    )
    append_event(
        conn,
        project_id,
        "CONFLICT_MERGED",
        "conflict",
        source_id,
        actor,
        {"merged_into": target_id, "members": merged},
        recorded_at=recorded_at,
    )


def _close_superseded_conflicts(
    conn: sqlite3.Connection,
    project_id: str,
    conflict_ids: Iterable[str],
    new_fact_id: str,
    recorded_at: str,
    actor: str,
) -> None:
    """Resolve an open conflict when every competing claim has been superseded."""

    for conflict_id in sorted(set(conflict_ids)):
        conflict = conn.execute(
            "SELECT conflict_id FROM conflicts WHERE conflict_id=? AND status='open'",
            (conflict_id,),
        ).fetchone()
        if not conflict:
            continue
        active = conn.execute(
            "SELECT COUNT(*) AS n FROM conflict_members m JOIN facts f ON f.fact_id=m.fact_id "
            "WHERE m.conflict_id=? AND f.status IN ('asserted','confirmed','contested')",
            (conflict_id,),
        ).fetchone()
        if int(active["n"]) > 0:
            continue
        conn.execute(
            "INSERT OR REPLACE INTO conflict_members(conflict_id, fact_id, position, score) "
            "VALUES (?, ?, 'winner', NULL)",
            (conflict_id, new_fact_id),
        )
        conn.execute(
            "UPDATE conflicts SET status='resolved', resolved_at=?, resolution_method='recency', "
            "resolution_rationale=?, winner_fact_id=? WHERE conflict_id=?",
            (
                recorded_at,
                f"All competing claims were superseded by {new_fact_id}.",
                new_fact_id,
                conflict_id,
            ),
        )
        append_event(
            conn,
            project_id,
            "CONFLICT_RESOLVED",
            "conflict",
            conflict_id,
            actor,
            {
                "winner": new_fact_id,
                "method": "recency",
                "reason": "all competing claims were superseded",
            },
            recorded_at=recorded_at,
        )


def _open_conflict(
    conn: sqlite3.Connection,
    project_id: str,
    candidate: CandidateFact,
    subject_id: str,
    candidate_fact_id: str,
    peers: list[sqlite3.Row],
    recorded_at: str,
    actor: str,
) -> tuple[str, list[str], dict[str, Any]]:
    scope = scope_key(candidate.scope)
    contested: list[str] = []

    # A subject/predicate/scope can only have one open conflict. A second
    # conflicting claim must extend the existing conflict, not spawn a new one
    # that leaves the original with stale members.
    open_conflicts = conn.execute(
        "SELECT conflict_id FROM conflicts WHERE project_id=? AND subject_id=? AND predicate=? "
        "AND scope_key=? AND status='open' ORDER BY opened_at, conflict_id",
        (project_id, subject_id, candidate.predicate, scope),
    ).fetchall()

    created = not open_conflicts
    if open_conflicts:
        conflict_id = open_conflicts[0]["conflict_id"]
        for extra in open_conflicts[1:]:
            _merge_open_conflict(
                conn, project_id, conflict_id, extra["conflict_id"], recorded_at, actor
            )
    else:
        conflict_id = new_id("cfl")
        conn.execute(
            "INSERT INTO conflicts(conflict_id, project_id, subject_id, predicate, scope_key, severity, "
            "status, opened_at, resolved_at, resolution_method, resolution_rationale, winner_fact_id, attributes_json) "
            "VALUES (?, ?, ?, ?, ?, 'low', 'open', ?, NULL, NULL, NULL, NULL, '{}')",
            (conflict_id, project_id, subject_id, candidate.predicate, scope, recorded_at),
        )

    # Candidate is already inserted as contested with its status event logged.
    conn.execute("UPDATE facts SET conflict_id=? WHERE fact_id=?", (conflict_id, candidate_fact_id))
    conn.execute(
        "INSERT OR REPLACE INTO conflict_members(conflict_id, fact_id, position, score) "
        "VALUES (?, ?, 'contender', NULL)",
        (conflict_id, candidate_fact_id),
    )
    contested.append(candidate_fact_id)

    for peer in peers:
        current = conn.execute(
            "SELECT status FROM facts WHERE fact_id=?", (peer["fact_id"],)
        ).fetchone()
        if current is not None and current["status"] != "contested":
            conn.execute(
                "UPDATE facts SET status='contested', conflict_id=? WHERE fact_id=?",
                (conflict_id, peer["fact_id"]),
            )
            _set_status(
                conn,
                project_id,
                peer["fact_id"],
                "contested",
                recorded_at,
                actor,
                "FACT_CONTESTED",
                {"conflict_id": conflict_id, "reason": "overlapping exclusive value"},
            )
        else:
            conn.execute(
                "UPDATE facts SET conflict_id=? WHERE fact_id=?",
                (conflict_id, peer["fact_id"]),
            )
        conn.execute(
            "INSERT OR REPLACE INTO conflict_members(conflict_id, fact_id, position, score) "
            "VALUES (?, ?, 'contender', NULL)",
            (conflict_id, peer["fact_id"]),
        )
        if peer["fact_id"] not in contested:
            contested.append(peer["fact_id"])

    member_rows = conn.execute(
        "SELECT f.* FROM conflict_members m JOIN facts f ON f.fact_id=m.fact_id "
        "WHERE m.conflict_id=?",
        (conflict_id,),
    ).fetchall()
    severity = _severity(candidate.predicate, scope, member_rows)
    conn.execute(
        "UPDATE conflicts SET severity=? WHERE conflict_id=?", (severity, conflict_id)
    )

    append_event(
        conn,
        project_id,
        "CONFLICT_OPENED" if created else "CONFLICT_EXPANDED",
        "conflict",
        conflict_id,
        actor,
        {
            "subject": candidate.subject,
            "predicate": candidate.predicate,
            "scope": candidate.scope,
            "severity": severity,
            "members": [row["fact_id"] for row in member_rows],
        },
        recorded_at=recorded_at,
    )
    suggestion = _suggest_for_conflict(conn, conflict_id, candidate.predicate, scope)
    return conflict_id, contested, suggestion


# ---------------------------------------------------------------------------
# Record fact
# ---------------------------------------------------------------------------


def _validate(candidate: CandidateFact) -> str | None:
    if not candidate.evidence:
        return "At least one source/evidence record is required; unsupported claims are rejected."
    for evidence in candidate.evidence:
        if not evidence.source_uri.strip():
            return "Every evidence record must have a non-empty source URI."
    if candidate.valid_to is not None and candidate.valid_to <= candidate.valid_from:
        return "valid_to must be later than valid_from."
    return None


def _record_ingest_result(
    conn: sqlite3.Connection,
    project_id: str,
    candidate: CandidateFact,
    outcome: str,
    reason: str,
    recorded_at: str,
    fact_id: str | None,
    conflict_id: str | None,
) -> None:
    conn.execute(
        "INSERT INTO ingest_results(result_id, project_id, recorded_at, outcome, reason, "
        "subject_label, predicate, object_text, scope_key, fact_id, conflict_id, candidate_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            new_id("ing"),
            project_id,
            recorded_at,
            outcome,
            reason,
            candidate.subject,
            candidate.predicate,
            candidate.object,
            scope_key(candidate.scope),
            fact_id,
            conflict_id,
            candidate.model_dump_json(),
        ),
    )


def _touch_meta(conn: sqlite3.Connection, project_id: str) -> None:
    row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS n FROM events").fetchone()
    conn.execute(
        "UPDATE projections_meta SET last_event_seq=?, updated_at=? WHERE project_id=?",
        (int(row["n"]), utcnow_iso(), project_id),
    )


def _reject_fingerprint(candidate: CandidateFact) -> str:
    payload = candidate.model_dump(mode="json")
    # The recording time and actor are not part of the claim. Ignoring them
    # makes a repeated rejection of the exact same unsupported claim idempotent.
    payload.pop("recorded_at", None)
    payload.pop("actor", None)
    return fingerprint(payload)


def _seen_rejected(
    conn: sqlite3.Connection, project_id: str, candidate: CandidateFact
) -> bool:
    target = _reject_fingerprint(candidate)
    rows = conn.execute(
        "SELECT candidate_json FROM ingest_results WHERE project_id=? AND outcome='REJECT'",
        (project_id,),
    ).fetchall()
    for row in rows:
        try:
            payload = json.loads(row["candidate_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        payload.pop("recorded_at", None)
        payload.pop("actor", None)
        if fingerprint(payload) == target:
            return True
    return False


def record_fact(
    conn: sqlite3.Connection,
    project_id: str,
    candidate: CandidateFact,
    actor: str | None = None,
) -> IngestResult:
    actor = actor or candidate.actor
    recorded_at = candidate.recorded_at or utcnow_iso()
    reason = _validate(candidate)
    if reason:
        with conn:
            ensure_project(conn, project_id)
            if _seen_rejected(conn, project_id, candidate):
                # The same unsupported claim was already refused. Keep the
                # ledger and ingestion projection stable instead of re-logging.
                return IngestResult(
                    outcome="DUPLICATE",
                    reason=f"Duplicate rejected claim ignored; already refused ({reason})",
                    duplicate=True,
                )
            ingestion_id = new_id("ing")
            append_event(
                conn,
                project_id,
                "INGEST_REJECTED",
                "ingest",
                ingestion_id,
                actor,
                {"reason": reason, "candidate": candidate.model_dump(mode="json")},
                recorded_at=recorded_at,
            )
            _record_ingest_result(
                conn, project_id, candidate, "REJECT", reason, recorded_at, None, None
            )
            _touch_meta(conn, project_id)
        return IngestResult(outcome="REJECT", reason=reason)

    policies = load_policies()
    predicate = predicate_config(candidate.predicate, policies)
    exclusive = (
        predicate.get("cardinality") == "one"
        and predicate.get("conflict_mode") == "exclusive"
    )
    scope = scope_key(candidate.scope)
    created_entities: list[str] = []

    with conn:
        ensure_project(conn, project_id)
        subject_id = ensure_entity(
            conn, project_id, candidate.subject, candidate.subject_type, actor, created_entities
        )
        object_entity_id: str | None = None
        if candidate.object_kind == "entity":
            object_entity_id = ensure_entity(
                conn, project_id, candidate.object, candidate.object_type, actor, created_entities
            )
            object_value = object_entity_id
        else:
            object_value = norm_label(candidate.object)

        evidence_rows = [
            _ensure_evidence(conn, project_id, evidence, recorded_at, actor)
            for evidence in candidate.evidence
        ]
        evidence_hashes = [row[1] for row in evidence_rows]
        key = idempotency_key(
            project_id,
            subject_id,
            candidate.predicate,
            object_value,
            scope,
            candidate.valid_from,
            evidence_hashes,
        )
        previous = conn.execute("SELECT fact_id FROM ingest_keys WHERE key=?", (key,)).fetchone()
        if previous:
            fact_id = previous["fact_id"]
            added = False
            for ev_id, _, _ in evidence_rows:
                added = _link_evidence(conn, fact_id, ev_id) or added
            if added:
                reason_text = (
                    "Duplicate claim matched an existing fact; the new source was attached "
                    "as corroboration."
                )
                append_event(
                    conn,
                    project_id,
                    "EVIDENCE_ATTACHED",
                    "fact",
                    fact_id,
                    actor,
                    {"reason": "idempotent re-ingestion attached previously unseen evidence"},
                    recorded_at=recorded_at,
                )
                _record_ingest_result(
                    conn, project_id, candidate, "ADD", reason_text, recorded_at, fact_id, None
                )
                _touch_meta(conn, project_id)
                return IngestResult(
                    outcome="ADD",
                    reason=reason_text,
                    fact_id=fact_id,
                    evidence_count=_evidence_count(conn, fact_id),
                    entities_created=created_entities,
                    duplicate=False,
                )
            return IngestResult(
                outcome="DUPLICATE",
                reason="Duplicate ingestion ignored; identical claim and evidence already exist.",
                fact_id=fact_id,
                evidence_count=_evidence_count(conn, fact_id),
                entities_created=created_entities,
                duplicate=True,
            )

        peers = _active_peers(
            conn, project_id, subject_id, candidate.predicate, scope,
            candidate.valid_from, candidate.valid_to,
        )
        same_value = [
            row for row in peers if _same_value(row, object_entity_id,
                                                candidate.object if candidate.object_kind == "literal" else None)
        ]

        if same_value:
            peer = same_value[0]
            added = False
            last_trust = "untrusted"
            for ev_id, _, trust in evidence_rows:
                added = _link_evidence(conn, peer["fact_id"], ev_id) or added
                last_trust = trust
            best_authority = max(float(peer["source_authority"]), candidate.authority)
            best_confidence = max(float(peer["confidence"]), candidate.confidence)
            improved = (
                best_confidence > float(peer["confidence"])
                or best_authority > float(peer["source_authority"])
            )
            conn.execute(
                "INSERT OR IGNORE INTO ingest_keys(key, fact_id, created_at) VALUES (?, ?, ?)",
                (key, peer["fact_id"], recorded_at),
            )
            if not added and not improved:
                return IngestResult(
                    outcome="DUPLICATE",
                    reason="Duplicate ingestion ignored; identical claim and evidence already exist on the matching fact.",
                    fact_id=peer["fact_id"],
                    evidence_count=_evidence_count(conn, peer["fact_id"]),
                    entities_created=created_entities,
                    duplicate=True,
                )
            conn.execute(
                "UPDATE facts SET confidence=?, source_authority=?, evidence_status='supported' "
                "WHERE fact_id=?",
                (best_confidence, best_authority, peer["fact_id"]),
            )
            if added:
                append_event(
                    conn,
                    project_id,
                    "EVIDENCE_ATTACHED",
                    "fact",
                    peer["fact_id"],
                    actor,
                    {"reason": "corroborating source attached", "trust": last_trust},
                    recorded_at=recorded_at,
                )
            result = IngestResult(
                outcome="ADD",
                reason="The claim matches an existing fact; the new source was attached as corroboration.",
                fact_id=peer["fact_id"],
                evidence_count=_evidence_count(conn, peer["fact_id"]),
                entities_created=created_entities,
            )
            _record_ingest_result(conn, project_id, candidate, result.outcome, result.reason,
                                  recorded_at, peer["fact_id"], None)
            _touch_meta(conn, project_id)
            return result

        change = _effective_change(candidate)
        different = [row for row in peers if not _same_value(row, object_entity_id, candidate.object)]

        # Explicit sequence: insert first, then decide outcome.
        supersedable = [
            row for row in different
            if change == "supersede" and row["valid_from"] < candidate.valid_from
        ]
        supersedes_row = supersedable[0] if supersedable else None
        conflict_now = bool(
            exclusive and different and (change != "supersede" or not supersedable)
        )

        fact_id = _insert_fact(
            conn,
            project_id,
            candidate,
            subject_id,
            object_entity_id,
            recorded_at,
            actor,
            status="contested" if conflict_now else "asserted",
            supersedes=supersedes_row,
        )
        for ev_id, _, _ in evidence_rows:
            _link_evidence(conn, fact_id, ev_id)
        conn.execute(
            "INSERT OR IGNORE INTO ingest_keys(key, fact_id, created_at) VALUES (?, ?, ?)",
            (key, fact_id, recorded_at),
        )

        conflict_id: str | None = None
        contested: list[str] = []
        suggestion: dict[str, Any] | None = None
        superseded_ids: list[str] = []

        if conflict_now:
            conflict_id, contested, suggestion = _open_conflict(
                conn, project_id, candidate, subject_id, fact_id, different, recorded_at, actor
            )
            outcome = "CONFLICT"
            reason = (
                "Overlapping exclusive values in the same context; both facts are preserved "
                "and flagged contested pending review."
            )
        elif supersedable:
            superseded_conflicts = {
                old["conflict_id"] for old in supersedable if old["conflict_id"]
            }
            for old in supersedable:
                _supersede(conn, project_id, old, fact_id, candidate.valid_from, recorded_at, actor)
                superseded_ids.append(old["fact_id"])
            if superseded_conflicts:
                _close_superseded_conflicts(
                    conn, project_id, superseded_conflicts, fact_id, recorded_at, actor
                )
            outcome = "SUPERSEDE"
            reason = (
                f"Explicit change: previous value closed at {candidate.valid_from} and preserved "
                "as historical."
            )
        else:
            coexists = _has_other_active(
                conn, project_id, candidate.predicate, exclude_fact_id=fact_id
            )
            outcome = "COEXIST" if coexists else "ADD"
            if not exclusive:
                reason = (
                    "Multi-valued predicate: the fact coexists without a value conflict."
                    if coexists
                    else "New multi-valued fact recorded; the predicate allows coexistence."
                )
            elif coexists:
                reason = (
                    "Different subject or scope: the fact coexists with other active facts "
                    "and is not treated as a contradiction."
                )
            else:
                reason = "New fact recorded; no overlapping exclusive value exists."

        result = IngestResult(
            outcome=outcome,
            reason=reason,
            fact_id=fact_id,
            conflict_id=conflict_id,
            evidence_count=_evidence_count(conn, fact_id),
            entities_created=created_entities,
            superseded_fact_ids=superseded_ids,
            contested_fact_ids=contested,
            suggested_winner=(suggestion or {}).get("winner_fact_id"),
            suggestion_reason=(suggestion or {}).get("reason"),
        )
        _record_ingest_result(
            conn, project_id, candidate, result.outcome, result.reason, recorded_at,
            fact_id, conflict_id,
        )
        _touch_meta(conn, project_id)
        return result


# ---------------------------------------------------------------------------
# Resolution and reads
# ---------------------------------------------------------------------------


def resolve_conflict(
    conn: sqlite3.Connection,
    conflict_id: str,
    winner_fact_id: str,
    method: str = "human",
    rationale: str = "",
    actor: str = "human:reviewer",
) -> ResolveResult:
    now = utcnow_iso()
    with conn:
        conflict = conn.execute("SELECT * FROM conflicts WHERE conflict_id=?", (conflict_id,)).fetchone()
        if not conflict:
            raise ValueError(f"unknown conflict: {conflict_id}")
        members = conn.execute(
            "SELECT * FROM conflict_members WHERE conflict_id=?", (conflict_id,)
        ).fetchall()
        member_ids = [row["fact_id"] for row in members]
        if winner_fact_id not in member_ids:
            raise ValueError("winner must be a member of the conflict")
        losers = [fact_id for fact_id in member_ids if fact_id != winner_fact_id]

        conn.execute(
            "UPDATE facts SET status='confirmed', conflict_id=NULL, evidence_status='supported' "
            "WHERE fact_id=?",
            (winner_fact_id,),
        )
        _set_status(
            conn, conflict["project_id"], winner_fact_id, "confirmed", now, actor,
            "FACT_CONFIRMED", {"conflict_id": conflict_id, "resolution": method},
        )
        for loser in losers:
            conn.execute(
                "UPDATE facts SET status='retracted', superseded_at=?, superseded_by_fact_id=?, "
                "conflict_id=NULL WHERE fact_id=?",
                (now, winner_fact_id, loser),
            )
            _set_status(
                conn, conflict["project_id"], loser, "retracted", now, actor,
                "FACT_RETRACTED",
                {"conflict_id": conflict_id, "winner": winner_fact_id, "rationale": rationale},
            )
            conn.execute(
                "UPDATE conflict_members SET position='loser' WHERE conflict_id=? AND fact_id=?",
                (conflict_id, loser),
            )
        conn.execute(
            "UPDATE conflict_members SET position='winner' WHERE conflict_id=? AND fact_id=?",
            (conflict_id, winner_fact_id),
        )
        conn.execute(
            "UPDATE conflicts SET status='resolved', resolved_at=?, resolution_method=?, "
            "resolution_rationale=?, winner_fact_id=? WHERE conflict_id=?",
            (now, method, rationale, winner_fact_id, conflict_id),
        )
        append_event(
            conn,
            conflict["project_id"],
            "CONFLICT_RESOLVED",
            "conflict",
            conflict_id,
            actor,
            {
                "winner": winner_fact_id,
                "losers": losers,
                "method": method,
                "rationale": rationale,
            },
            recorded_at=now,
        )
        _touch_meta(conn, conflict["project_id"])
    return ResolveResult(
        conflict_id=conflict_id,
        winner_fact_id=winner_fact_id,
        loser_fact_ids=losers,
    )


def keep_conflict_unresolved(
    conn: sqlite3.Connection,
    conflict_id: str,
    rationale: str = "",
    actor: str = "human:reviewer",
) -> dict[str, Any]:
    """Record a human decision to leave a conflict open.

    The conflicts stays ``open`` and every claim keeps its ``contested`` status;
    only an append-only audit event and a deferral counter are added. This is the
    explicit "keep unresolved" control in the UI.
    """

    now = utcnow_iso()
    with conn:
        conflict = conn.execute(
            "SELECT * FROM conflicts WHERE conflict_id=?", (conflict_id,)
        ).fetchone()
        if not conflict:
            raise ValueError(f"unknown conflict: {conflict_id}")
        if conflict["status"] != "open":
            raise ValueError("only an open conflict can be kept unresolved")
        try:
            attributes = json.loads(conflict["attributes_json"] or "{}")
        except json.JSONDecodeError:
            attributes = {}
        deferred = attributes.get("deferred") or {}
        deferred["count"] = int(deferred.get("count", 0)) + 1
        deferred["last_deferred_at"] = now
        deferred["last_rationale"] = rationale or "Kept open for further human review."
        attributes["deferred"] = deferred
        conn.execute(
            "UPDATE conflicts SET attributes_json=? WHERE conflict_id=?",
            (json.dumps(attributes, sort_keys=True), conflict_id),
        )
        append_event(
            conn,
            conflict["project_id"],
            "CONFLICT_DEFERRED",
            "conflict",
            conflict_id,
            actor,
            {
                "rationale": deferred["last_rationale"],
                "deferred_count": deferred["count"],
                "status": "open",
            },
            recorded_at=now,
        )
        _touch_meta(conn, conflict["project_id"])
    return {
        "conflict_id": conflict_id,
        "status": "open",
        "deferred_at": now,
        **deferred,
    }


def get_fact_row(conn: sqlite3.Connection, fact_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM facts WHERE fact_id=?", (fact_id,)).fetchone()


def attach_evidence(
    conn: sqlite3.Connection,
    project_id: str,
    fact_id: str,
    evidence: EvidenceIn,
    actor: str = "human:reviewer",
    role: str = "supports",
) -> str:
    with conn:
        ev_id, _, _ = _ensure_evidence(conn, project_id, evidence, utcnow_iso(), actor)
        _link_evidence(conn, fact_id, ev_id, role)
        append_event(
            conn, project_id, "EVIDENCE_ATTACHED", "fact", fact_id, actor,
            {"evidence_id": ev_id, "role": role},
        )
        _touch_meta(conn, project_id)
    return ev_id


def expire_facts(
    conn: sqlite3.Connection,
    project_id: str,
    fact_ids: Iterable[str],
    valid_to: str,
    actor: str = "system:repo-ingest",
    reason: str = "file or symbol modified in newer repository snapshot",
    recorded_at: str | None = None,
) -> int:
    """Close active facts cleanly as ``expired`` while preserving history and hash chain."""

    ids = [fid for fid in dict.fromkeys(fact_ids) if fid]
    if not ids:
        return 0
    now = to_timestamp_str(recorded_at) if recorded_at else utcnow_iso()
    close_date = valid_to[:10]
    expired_count = 0
    with conn:
        prev_row = conn.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = prev_row["hash"] if prev_row else "GENESIS"
        placeholders = ",".join("?" for _ in ids)
        rows = conn.execute(
            f"SELECT fact_id, valid_from, status FROM facts WHERE project_id=? AND fact_id IN ({placeholders})",
            [project_id, *ids],
        ).fetchall()
        for row in rows:
            if row["status"] not in ACTIVE_STATUSES:
                continue
            new_valid_to = close_date if close_date > row["valid_from"] else None
            if new_valid_to is not None:
                conn.execute(
                    "UPDATE facts SET status='expired', valid_to=?, superseded_at=? WHERE fact_id=?",
                    (new_valid_to, now, row["fact_id"]),
                )
            else:
                conn.execute(
                    "UPDATE facts SET status='expired', superseded_at=? WHERE fact_id=?",
                    (now, row["fact_id"]),
                )
            ev_id, prev_hash = append_event(
                conn,
                project_id,
                "FACT_EXPIRED",
                "fact",
                row["fact_id"],
                actor,
                {"valid_to": new_valid_to or close_date, "reason": reason},
                recorded_at=now,
                prev_hash=prev_hash,
                return_row=False,
            )
            _status_history(conn, row["fact_id"], "expired", now, ev_id)
            expired_count += 1
        if expired_count:
            conn.execute(f"DELETE FROM ingest_keys WHERE fact_id IN ({placeholders})", ids)
        _touch_meta(conn, project_id)
    return expired_count


def record_facts_batch(
    conn: sqlite3.Connection,
    project_id: str,
    candidates: Iterable[CandidateFact],
    actor: str = "system:repo-ingest",
    batch_size: int = 2000,
    record_ingest_log: bool = False,
) -> dict[str, Any]:
    """High-throughput batched ingestion preserving append-only events & hash chain.

    Exclusive predicates are delegated to :func:`record_fact` so full conflict
    detection runs. Multi-valued structural repository facts run through
    single-transaction batched writes with in-memory entity, key, and hash caching.
    """

    items = list(candidates)
    counts: dict[str, int] = {}
    fact_ids: list[str] = []
    entity_ids_by_key: dict[tuple[str, str], str] = {}
    if not items:
        return {"counts": counts, "fact_ids": fact_ids, "duplicates": 0, "written": 0}

    policies = load_policies()
    pred_cache: dict[str, bool] = {}

    def is_exclusive(pred: str) -> bool:
        if pred not in pred_cache:
            cfg = predicate_config(pred, policies)
            pred_cache[pred] = bool(
                cfg.get("cardinality") == "one" and cfg.get("conflict_mode") == "exclusive"
            )
        return pred_cache[pred]

    structural_items: list[CandidateFact] = []
    exclusive_items: list[CandidateFact] = []
    for cand in items:
        if (
            cand.evidence
            and not is_exclusive(cand.predicate)
            and cand.object_kind == "entity"
            and cand.subject_type in STRUCTURAL_ENTITY_TYPES
        ):
            structural_items.append(cand)
        else:
            exclusive_items.append(cand)

    duplicates = 0
    written = 0

    if structural_items:
        with conn:
            ensure_project(conn, project_id)
            for row in conn.execute(
                "SELECT entity_id, entity_type, norm_label FROM entities WHERE project_id=?",
                (project_id,),
            ).fetchall():
                entity_ids_by_key[(row["entity_type"], row["norm_label"])] = row["entity_id"]
            key_cache: dict[str, str] = {
                row["key"]: row["fact_id"]
                for row in conn.execute(
                    "SELECT ik.key, ik.fact_id FROM ingest_keys ik "
                    "JOIN facts f ON f.fact_id=ik.fact_id WHERE f.project_id=?",
                    (project_id,),
                ).fetchall()
            }
            active_triple_map: dict[tuple[str, str, str, str], str] = {}
            for row in conn.execute(
                "SELECT fact_id, subject_id, predicate, scope_key, object_entity_id "
                "FROM facts WHERE project_id=? AND status IN ('asserted','confirmed','contested') "
                "AND object_entity_id IS NOT NULL",
                (project_id,),
            ).fetchall():
                active_triple_map[
                    (row["subject_id"], row["predicate"], row["scope_key"], row["object_entity_id"])
                ] = row["fact_id"]
            existing_ev_ids = {
                row["evidence_id"]: row["content_hash"]
                for row in conn.execute(
                    "SELECT evidence_id, content_hash FROM evidence WHERE project_id=?",
                    (project_id,),
                ).fetchall()
            }
            prev_row = conn.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
            prev_hash = prev_row["hash"] if prev_row else "GENESIS"
            has_other_pred = {
                row["predicate"]
                for row in conn.execute(
                    "SELECT DISTINCT predicate FROM facts WHERE project_id=? "
                    "AND status IN ('asserted','confirmed','contested')",
                    (project_id,),
                ).fetchall()
            }

        def fast_entity(label: str, etype: str, ev_actor: str, ts: str) -> str:
            nonlocal prev_hash
            norm = norm_label(label)
            cache_key = (etype, norm)
            cached = entity_ids_by_key.get(cache_key)
            if cached:
                return cached
            eid = entity_id(project_id, etype, label)
            conn.execute(
                "INSERT OR IGNORE INTO entities(entity_id, project_id, entity_type, label, norm_label, "
                "status, created_at, updated_at, attributes_json) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, '{}')",
                (eid, project_id, etype, label.strip(), norm, ts, ts),
            )
            _, prev_hash = append_event(
                conn, project_id, "ENTITY_CREATED", "entity", eid, ev_actor,
                {"label": label, "entity_type": etype}, recorded_at=ts,
                prev_hash=prev_hash, return_row=False,
            )
            entity_ids_by_key[cache_key] = eid
            return eid

        for offset in range(0, len(structural_items), max(1, batch_size)):
            chunk = structural_items[offset : offset + max(1, batch_size)]
            with conn:
                for cand in chunk:
                    c_actor = cand.actor or actor
                    rec_at = cand.recorded_at or utcnow_iso()
                    subj_id = fast_entity(cand.subject, cand.subject_type, c_actor, rec_at)
                    obj_id = fast_entity(cand.object, cand.object_type, c_actor, rec_at)
                    scope = scope_key(cand.scope)

                    ev_ids: list[str] = []
                    ev_hashes: list[str] = []
                    for ev in cand.evidence:
                        digest = ev.content_hash or content_hash(
                            (ev.excerpt or f"{ev.source_uri}|{ev.source_location or ''}")
                        )
                        ev_id = evidence_id(project_id, ev.source_uri, ev.source_location, digest)
                        if ev_id not in existing_ev_ids:
                            captured = to_timestamp_str(ev.captured_at or rec_at)
                            meta = dict(ev.metadata)
                            if ev.source_date:
                                meta["source_date"] = ev.source_date
                            conn.execute(
                                "INSERT OR IGNORE INTO evidence(evidence_id, project_id, source_kind, source_uri, "
                                "source_location, content_hash, excerpt, captured_at, actor, extractor, trust_level, metadata_json) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                (
                                    ev_id, project_id, ev.source_kind, ev.source_uri,
                                    ev.source_location, digest, ev.excerpt, captured,
                                    ev.actor or c_actor, ev.extractor, ev.trust_level,
                                    json.dumps(meta, sort_keys=True),
                                ),
                            )
                            existing_ev_ids[ev_id] = digest
                        ev_ids.append(ev_id)
                        ev_hashes.append(existing_ev_ids[ev_id])

                    ikey = idempotency_key(
                        project_id, subj_id, cand.predicate, obj_id, scope, cand.valid_from, ev_hashes
                    )
                    if ikey in key_cache:
                        duplicates += 1
                        counts["DUPLICATE"] = counts.get("DUPLICATE", 0) + 1
                        fact_ids.append(key_cache[ikey])
                        continue

                    existing_fid = active_triple_map.get((subj_id, cand.predicate, scope, obj_id))
                    if existing_fid:
                        added = False
                        for ev_id in ev_ids:
                            added = _link_evidence(conn, existing_fid, ev_id) or added
                        conn.execute(
                            "INSERT OR IGNORE INTO ingest_keys(key, fact_id, created_at) VALUES (?, ?, ?)",
                            (ikey, existing_fid, rec_at),
                        )
                        key_cache[ikey] = existing_fid
                        fact_ids.append(existing_fid)
                        if not added:
                            duplicates += 1
                            counts["DUPLICATE"] = counts.get("DUPLICATE", 0) + 1
                        else:
                            _, prev_hash = append_event(
                                conn, project_id, "EVIDENCE_ATTACHED", "fact", existing_fid, c_actor,
                                {"reason": "corroborating source attached"}, recorded_at=rec_at,
                                prev_hash=prev_hash, return_row=False,
                            )
                            written += 1
                            counts["ADD"] = counts.get("ADD", 0) + 1
                        continue

                    fid = new_id("fact")
                    stmt = cand.display_statement()
                    conn.execute(
                        "INSERT INTO facts(fact_id, lineage_id, project_id, subject_id, predicate, scope_key, "
                        "polarity, object_kind, object_entity_id, object_literal, object_type, object_json, "
                        "statement, confidence, source_authority, status, valid_from, valid_to, valid_precision, "
                        "recorded_at, superseded_at, supersedes_fact_id, superseded_by_fact_id, version, "
                        "conflict_id, evidence_status, attributes_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, 1, 'entity', ?, NULL, ?, NULL, ?, ?, ?, 'asserted', ?, ?, 'day', "
                        "?, NULL, NULL, NULL, 1, NULL, 'supported', '{}')",
                        (
                            fid, fid, project_id, subj_id, cand.predicate, scope,
                            obj_id, cand.object_type, stmt, cand.confidence, cand.authority,
                            cand.valid_from, cand.valid_to, rec_at,
                        ),
                    )
                    ev_id_evt, prev_hash = append_event(
                        conn, project_id, "FACT_ASSERTED", "fact", fid, c_actor,
                        {
                            "subject": cand.subject,
                            "predicate": cand.predicate,
                            "object": cand.object,
                            "scope": cand.scope,
                            "valid_from": cand.valid_from,
                            "valid_to": cand.valid_to,
                            "confidence": cand.confidence,
                            "status": "asserted",
                            "statement": stmt,
                        },
                        recorded_at=rec_at, prev_hash=prev_hash, return_row=False,
                    )
                    _status_history(conn, fid, "asserted", rec_at, ev_id_evt)
                    for ev_id in ev_ids:
                        _link_evidence(conn, fid, ev_id)
                    conn.execute(
                        "INSERT OR IGNORE INTO ingest_keys(key, fact_id, created_at) VALUES (?, ?, ?)",
                        (ikey, fid, rec_at),
                    )
                    key_cache[ikey] = fid
                    active_triple_map[(subj_id, cand.predicate, scope, obj_id)] = fid
                    fact_ids.append(fid)
                    outcome = "COEXIST" if cand.predicate in has_other_pred else "ADD"
                    has_other_pred.add(cand.predicate)
                    counts[outcome] = counts.get(outcome, 0) + 1
                    written += 1
                    if record_ingest_log:
                        _record_ingest_result(
                            conn, project_id, cand, outcome, "Batched repository ingestion.", rec_at, fid, None
                        )
                _touch_meta(conn, project_id)

    for cand in exclusive_items:
        res = record_fact(conn, project_id, cand, actor=cand.actor or actor)
        counts[res.outcome] = counts.get(res.outcome, 0) + 1
        if res.fact_id:
            fact_ids.append(res.fact_id)
        if res.duplicate:
            duplicates += 1
        else:
            written += 1

    return {"counts": counts, "fact_ids": fact_ids, "duplicates": duplicates, "written": written}
