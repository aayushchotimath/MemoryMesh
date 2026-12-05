from __future__ import annotations

import sqlite3

from memorymesh.demo_data import seed_demo
from memorymesh.events import verify_chain
from memorymesh.query import current_facts, explain, list_conflicts
from memorymesh.store import resolve_conflict


def test_every_fact_has_evidence(conn):
    seed_demo(conn)
    for fact in current_facts(conn, include_historical=True):
        assert fact["evidence_count"] >= 1
        assert fact["evidence"]
        assert all(item["source_uri"] for item in fact["evidence"])


def test_conflict_members_and_sources_visible(conn):
    seed_demo(conn)
    conflicts = list_conflicts(conn)
    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict["status"] == "open"
    assert len(conflict["members"]) == 2
    for member in conflict["members"]:
        assert member["status"] == "contested"
        assert member["evidence"]
        assert member["sources"]


def test_hash_chain_and_tamper_detection(conn):
    seed_demo(conn)
    assert verify_chain(conn) == (True, None)
    row = conn.execute("SELECT seq FROM events ORDER BY seq LIMIT 1").fetchone()
    conn.execute("UPDATE events SET payload_json='{}' WHERE seq=?", (row["seq"],))
    conn.commit()
    ok, bad = verify_chain(conn)
    assert ok is False
    assert bad == row["seq"]


def test_resolve_conflict_preserves_loser(conn):
    seed_demo(conn)
    conflict = list_conflicts(conn)[0]
    winner = [m for m in conflict["members"] if m["object_label"] == "Python 3.12"][0]
    loser = [m for m in conflict["members"] if m["object_label"] == "Python 3.10"][0]
    result = resolve_conflict(
        conn,
        conflict["conflict_id"],
        winner["fact_id"],
        method="human",
        rationale="ADR-012 is the reviewed migration record.",
    )
    assert result.winner_fact_id == winner["fact_id"]
    assert loser["fact_id"] in result.loser_fact_ids
    winner_after = [f for f in current_facts(conn, include_historical=True) if f["fact_id"] == winner["fact_id"]][0]
    loser_after = [f for f in current_facts(conn, include_historical=True) if f["fact_id"] == loser["fact_id"]][0]
    assert winner_after["status"] == "confirmed"
    assert loser_after["status"] == "retracted"
    assert verify_chain(conn) == (True, None)
    resolved = list_conflicts(conn, status="resolved")
    assert resolved and resolved[0]["winner_fact_id"] == winner["fact_id"]


def test_explain_shows_status_history(conn):
    seed_demo(conn)
    conflict = list_conflicts(conn)[0]
    fact_id = conflict["members"][0]["fact_id"]
    explanation = explain(conn, fact_id)
    assert explanation
    assert explanation["fact"]["fact_id"] == fact_id
    assert explanation["status_history"]
    assert explanation["events"]
    assert explanation["conflict"]["conflict_id"] == conflict["conflict_id"]
