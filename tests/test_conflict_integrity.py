from __future__ import annotations

from memorymesh.events import verify_chain
from memorymesh.query import current_facts, list_conflicts
from memorymesh.store import resolve_conflict


def test_second_conflicting_claim_reuses_open_conflict(record, conn):
    base, _ = record(valid_from="2026-10-12", obj="Python 3.12")
    first_claim, _ = record(
        valid_from="2026-10-18",
        obj="Python 3.10",
        confidence=0.55,
        authority=0.35,
        evidence_uri="slack://thread-1",
    )
    assert first_claim.outcome == "CONFLICT"

    second_claim, _ = record(
        valid_from="2026-11-02",
        obj="Python 3.13",
        confidence=0.60,
        authority=0.40,
        evidence_uri="slack://thread-2",
    )
    assert second_claim.outcome == "CONFLICT"

    # One canonical conflict per subject/predicate/scope, never overlapping ones.
    open_conflicts = list_conflicts(conn)
    assert len(open_conflicts) == 1
    conflict = open_conflicts[0]
    assert conflict["conflict_id"] == first_claim.conflict_id
    assert conflict["conflict_id"] == second_claim.conflict_id

    member_ids = {member["fact_id"] for member in conflict["members"]}
    assert member_ids == {base.fact_id, first_claim.fact_id, second_claim.fact_id}
    assert set(second_claim.contested_fact_ids) == member_ids
    assert all(member["status"] == "contested" for member in conflict["members"])
    assert conflict["suggestion"]

    # Every contested fact points at the same conflict; no orphan/stale conflict.
    contested = [fact for fact in current_facts(conn) if fact["status"] == "contested"]
    assert {fact["conflict_id"] for fact in contested} == {conflict["conflict_id"]}
    assert all(
        item["status"] == "open" for item in list_conflicts(conn, status=None)
    )
    assert verify_chain(conn) == (True, None)


def test_superseding_contested_claims_closes_open_conflict(record, conn):
    base, _ = record(valid_from="2026-10-12", obj="Python 3.12")
    claim, _ = record(
        valid_from="2026-10-18",
        obj="Python 3.10",
        confidence=0.55,
        authority=0.35,
        evidence_uri="slack://thread-1",
    )
    assert claim.outcome == "CONFLICT"

    migration, _ = record(
        valid_from="2026-11-01",
        obj="Python 3.14",
        change="supersede",
        evidence_uri="docs://migration-3-14",
    )
    assert migration.outcome == "SUPERSEDE"
    assert set(migration.superseded_fact_ids) == {base.fact_id, claim.fact_id}

    # All competing claims are now historical, so nothing is left to review.
    assert list_conflicts(conn) == []
    resolved = list_conflicts(conn, status="resolved")
    assert len(resolved) == 1
    assert resolved[0]["conflict_id"] == claim.conflict_id
    assert resolved[0]["winner_fact_id"] == migration.fact_id
    assert resolved[0]["resolution_method"] == "recency"

    active = current_facts(conn)
    assert [fact["object_label"] for fact in active] == ["Python 3.14"]
    assert active[0]["status"] == "asserted"
    assert verify_chain(conn) == (True, None)


def test_resolved_conflict_then_new_claim_opens_fresh_conflict(record, conn):
    base, _ = record(valid_from="2026-10-12", obj="Python 3.12")
    first_claim, _ = record(
        valid_from="2026-10-18",
        obj="Python 3.10",
        confidence=0.55,
        authority=0.35,
        evidence_uri="slack://thread-1",
    )
    assert first_claim.outcome == "CONFLICT"

    resolve_conflict(
        conn,
        first_claim.conflict_id,
        base.fact_id,
        method="human",
        rationale="ADR-012 is the reviewed migration record.",
    )
    assert list_conflicts(conn) == []
    resolved = list_conflicts(conn, status="resolved")
    assert len(resolved) == 1
    assert resolved[0]["conflict_id"] == first_claim.conflict_id
    assert resolved[0]["winner_fact_id"] == base.fact_id

    # A later competing claim must open a new conflict against the confirmed winner.
    second_claim, _ = record(
        valid_from="2026-11-05",
        obj="Python 3.14",
        confidence=0.5,
        authority=0.3,
        evidence_uri="slack://thread-3",
    )
    assert second_claim.outcome == "CONFLICT"
    assert second_claim.conflict_id != first_claim.conflict_id

    open_conflicts = list_conflicts(conn)
    assert len(open_conflicts) == 1
    assert open_conflicts[0]["conflict_id"] == second_claim.conflict_id
    member_ids = {member["fact_id"] for member in open_conflicts[0]["members"]}
    assert member_ids == {base.fact_id, second_claim.fact_id}

    # Resolving the second conflict is independent and keeps both audit trails.
    resolve_conflict(
        conn,
        second_claim.conflict_id,
        base.fact_id,
        method="human",
        rationale="The migration record still wins.",
    )
    assert list_conflicts(conn) == []
    assert len(list_conflicts(conn, status="resolved")) == 2
    assert verify_chain(conn) == (True, None)
