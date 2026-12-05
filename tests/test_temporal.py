from __future__ import annotations

from memorymesh.demo_data import seed_demo
from memorymesh.query import (
    as_known_facts,
    as_of_facts,
    current_facts,
    get_fact,
    search,
)


def _objects(facts):
    return {(fact["subject_label"], fact["object_label"]) for fact in facts}


def test_current_state_is_correct(conn):
    seed_demo(conn)
    current = current_facts(conn)
    assert ("backend", "Python 3.12") in _objects(current)
    assert ("backend", "Python 3.10") in _objects(current)  # contested claim remains visible
    assert ("legacy-worker", "Python 3.10") in _objects(current)
    assert ("cache", "Valkey") in _objects(current)
    assert ("cache", "Redis") not in _objects(current)  # superseded


def test_as_of_returns_the_past(conn):
    seed_demo(conn)
    early = as_of_facts(conn, as_of="2026-10-05")
    assert _objects(early) == {("backend", "Python 3.10")}

    middle = as_of_facts(conn, as_of="2026-10-16")
    assert ("backend", "Python 3.12") in _objects(middle)
    assert ("backend", "Python 3.10") not in _objects(middle)
    assert ("legacy-worker", "Python 3.10") in _objects(middle)

    late = as_of_facts(conn, as_of="2026-10-25")
    assert ("backend", "Python 3.12") in _objects(late)
    assert ("cache", "Valkey") in _objects(late)
    assert ("cache", "Redis") not in _objects(late)


def test_as_known_transaction_time(conn):
    seed_demo(conn)
    early = as_known_facts(conn, as_known="2026-10-05")
    assert _objects(early) == {("backend", "Python 3.10")}

    known = as_known_facts(conn, as_known="2026-10-20")
    objects = _objects(known)
    assert ("backend", "Python 3.12") in objects
    assert ("legacy-worker", "Python 3.10") in objects
    assert ("cache", "Redis") in objects
    assert ("cache", "Valkey") not in objects


def test_history_is_preserved(conn):
    seed_demo(conn)
    old = [f for f in current_facts(conn, include_historical=True) if f["object_label"] == "Python 3.10" and f["subject_label"] == "backend"]
    assert old, "the original Python 3.10 fact must still exist"
    assert any(fact["status"] == "superseded" for fact in old)
    old_id = old[0]["fact_id"]
    assert get_fact(conn, old_id) is not None
    assert get_fact(conn, old_id)["valid_to"] == "2026-10-12"


def test_different_environments_are_not_contradictions(record, conn):
    production, _ = record(env="production", obj="Python 3.12")
    staging, _ = record(env="staging", obj="Python 3.10", evidence_uri="test://staging")
    assert staging.outcome == "COEXIST"
    assert not production.conflict_id
    assert not staging.conflict_id
    assert [f["object_label"] for f in current_facts(conn, env="production")] == ["Python 3.12"]
    assert [f["object_label"] for f in current_facts(conn, env="staging")] == ["Python 3.10"]


def test_contextual_search_uses_scope_and_source(conn):
    seed_demo(conn)
    answer = search(conn, question="What runtime does the production backend use?", include_contested=True)
    assert answer["facts"]
    assert answer["facts"][0]["subject_label"] == "backend"
    assert answer["facts"][0]["object_label"] == "Python 3.12"
    assert all(fact["sources"] for fact in answer["facts"])
    assert "source" in answer["answer"].lower()

    legacy = search(conn, question="What does the legacy worker use?")
    assert legacy["facts"][0]["subject_label"] == "legacy-worker"
    assert legacy["facts"][0]["object_label"] == "Python 3.10"

    cache = search(conn, question="What cache does production use?")
    assert cache["facts"][0]["subject_label"] == "cache"
    assert cache["facts"][0]["object_label"] == "Valkey"


def test_search_as_of(conn):
    seed_demo(conn)
    answer = search(conn, question="What runtime does the production backend use?", as_of="2026-10-05")
    assert answer["facts"]
    assert answer["facts"][0]["object_label"] == "Python 3.10"
    assert "As of 2026-10-05" in answer["answer"]
