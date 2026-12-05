"""Append-only, hash-chained event ledger."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Iterator

from .clock import to_timestamp_str, utcnow_iso
from .ids import new_id


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _event_hash(prev_hash: str, event: dict[str, Any]) -> str:
    return hashlib.sha256(
        (prev_hash + "\n" + canonical_json(event)).encode("utf-8")
    ).hexdigest()


def append_event(
    conn: sqlite3.Connection,
    project_id: str,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    actor: str,
    payload: dict[str, Any] | None = None,
    recorded_at: str | None = None,
    prev_hash: str | None = None,
    return_row: bool = True,
) -> Any:
    """Append one event and return its stored row (or ``(event_id, hash)`` when ``return_row=False``).

    The caller is responsible for keeping this inside the same transaction as
    the projection update.
    """

    if prev_hash is None:
        previous = conn.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = previous["hash"] if previous else "GENESIS"
    event = {
        "event_id": new_id("evt"),
        "project_id": project_id,
        "event_type": event_type,
        "aggregate_type": aggregate_type,
        "aggregate_id": aggregate_id,
        "actor": actor,
        "recorded_at": to_timestamp_str(recorded_at) if recorded_at else utcnow_iso(),
        "payload": payload or {},
    }
    digest = _event_hash(prev_hash, event)
    conn.execute(
        "INSERT INTO events(event_id, project_id, event_type, aggregate_type, aggregate_id, "
        "actor, recorded_at, payload_json, prev_hash, hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            event["event_id"],
            event["project_id"],
            event["event_type"],
            event["aggregate_type"],
            event["aggregate_id"],
            event["actor"],
            event["recorded_at"],
            canonical_json(event["payload"]),
            prev_hash,
            digest,
        ),
    )
    if not return_row:
        return event["event_id"], digest
    return conn.execute("SELECT * FROM events WHERE event_id=?", (event["event_id"],)).fetchone()


def verify_chain(conn: sqlite3.Connection) -> tuple[bool, int | None]:
    """Recompute the chain; return (ok, first_bad_seq)."""

    prev_hash = "GENESIS"
    rows = conn.execute("SELECT * FROM events ORDER BY seq").fetchall()
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            return False, int(row["seq"])
        event = {
            "event_id": row["event_id"],
            "project_id": row["project_id"],
            "event_type": row["event_type"],
            "aggregate_type": row["aggregate_type"],
            "aggregate_id": row["aggregate_id"],
            "actor": row["actor"],
            "recorded_at": row["recorded_at"],
            "payload": payload,
        }
        expected = _event_hash(prev_hash, event)
        if row["prev_hash"] != prev_hash or row["hash"] != expected:
            return False, int(row["seq"])
        prev_hash = row["hash"]
    return True, None


def iter_events(
    conn: sqlite3.Connection,
    project_id: str | None = None,
    aggregate_type: str | None = None,
    aggregate_id: str | None = None,
    limit: int | None = None,
) -> Iterator[sqlite3.Row]:
    clauses: list[str] = []
    params: list[Any] = []
    if project_id:
        clauses.append("project_id=?")
        params.append(project_id)
    if aggregate_type:
        clauses.append("aggregate_type=?")
        params.append(aggregate_type)
    if aggregate_id:
        clauses.append("aggregate_id=?")
        params.append(aggregate_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    order = " ORDER BY seq DESC" if limit else " ORDER BY seq ASC"
    sql = f"SELECT * FROM events{where}{order}"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    yield from conn.execute(sql, params)


def event_count(conn: sqlite3.Connection, project_id: str | None = None) -> int:
    if project_id:
        row = conn.execute("SELECT COUNT(*) AS n FROM events WHERE project_id=?", (project_id,)).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()
    return int(row["n"])


def last_seq(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS n FROM events").fetchone()
    return int(row["n"])
