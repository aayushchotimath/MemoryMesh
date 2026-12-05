from __future__ import annotations

from memorymesh.demo_data import seed_demo
from memorymesh.query import current_facts, list_conflicts, recent_ingestions


def test_add_outcome(record, conn):
    result, _ = record()
    assert result.outcome == "ADD"
    assert result.fact_id
    facts = current_facts(conn)
    assert len(facts) == 1
    assert facts[0]["status"] == "asserted"
    assert facts[0]["evidence_count"] == 1


def test_supersede_outcome(record, conn):
    first, _ = record(valid_from="2026-10-01", obj="Python 3.10")
    assert first.outcome == "ADD"
    second, _ = record(
        valid_from="2026-10-12", obj="Python 3.12", change="supersede", evidence_uri="test://migration"
    )
    assert second.outcome == "SUPERSEDE"
    assert first.fact_id in second.superseded_fact_ids
    old = [f for f in current_facts(conn, include_historical=True) if f["fact_id"] == first.fact_id][0]
    assert old["status"] == "superseded"
    assert old["valid_to"] == "2026-10-12"
    current = [f for f in current_facts(conn) if f["predicate"] == "uses_runtime"]
    assert [f["object_label"] for f in current] == ["Python 3.12"]


def test_coexist_different_environment(record, conn):
    prod, _ = record(env="production", obj="Python 3.12")
    staging, _ = record(env="staging", obj="Python 3.10", evidence_uri="test://staging")
    assert prod.outcome == "ADD"
    assert staging.outcome == "COEXIST"
    assert not list_conflicts(conn)
    prod_facts = current_facts(conn, env="production")
    staging_facts = current_facts(conn, env="staging")
    assert [f["object_label"] for f in prod_facts] == ["Python 3.12"]
    assert [f["object_label"] for f in staging_facts] == ["Python 3.10"]


def test_coexist_multi_valued_predicate(record, conn):
    first, _ = record(predicate="depends_on", obj="Redis")
    second, _ = record(predicate="depends_on", obj="S3", evidence_uri="test://s3")
    assert first.outcome == "ADD"
    assert second.outcome == "COEXIST"
    assert not list_conflicts(conn)
    assert len(current_facts(conn, predicate="depends_on")) == 2


def test_conflict_outcome(record, conn):
    base, _ = record(valid_from="2026-10-12", obj="Python 3.12")
    claim, candidate = record(
        valid_from="2026-10-18",
        obj="Python 3.10",
        confidence=0.55,
        authority=0.35,
        evidence_uri="slack://thread",
    )
    assert claim.outcome == "CONFLICT"
    assert claim.conflict_id
    facts = current_facts(conn)
    assert {f["fact_id"] for f in facts} == {base.fact_id, claim.fact_id}
    assert all(f["status"] == "contested" for f in facts)
    conflicts = list_conflicts(conn)
    assert len(conflicts) == 1
    assert conflicts[0]["status"] == "open"
    assert conflicts[0]["members"]
    assert all(member["sources"] for member in conflicts[0]["members"])
    assert conflicts[0]["suggestion"]


def test_reject_missing_evidence(record, conn):
    result, _ = record(with_evidence=False)
    assert result.outcome == "REJECT"
    assert "source" in result.reason.lower()
    assert current_facts(conn) == []
    attempts = recent_ingestions(conn)
    assert attempts[0]["outcome"] == "REJECT"


def test_seed_contains_all_five_outcomes(conn):
    summary = seed_demo(conn)
    assert set(summary["counts"]) == {"ADD", "SUPERSEDE", "COEXIST", "CONFLICT", "REJECT"}
