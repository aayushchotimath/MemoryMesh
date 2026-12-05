from __future__ import annotations

from memorymesh.db import connect, init_db
from memorymesh.events import verify_chain
from memorymesh.models import CandidateFact, EvidenceIn
from memorymesh.query import current_facts
from memorymesh.store import record_fact


def _candidate():
    return CandidateFact(
        subject="backend",
        predicate="uses_runtime",
        object="Python 3.12",
        scope={"env": "production"},
        valid_from="2026-10-12",
        confidence=0.95,
        authority=0.9,
        statement="Production backend uses Python 3.12.",
        evidence=[
            EvidenceIn(
                source_kind="doc",
                source_uri="test://persistence",
                excerpt="Persistence test evidence",
                trust_level="reviewed",
            )
        ],
    )


def test_data_persists_after_reconnect(tmp_path):
    path = tmp_path / "persist.db"
    init_db(path)
    first = connect(path)
    result = record_fact(first, "atlas", _candidate())
    assert result.outcome == "ADD"
    assert verify_chain(first) == (True, None)
    first.close()

    second = connect(path)
    try:
        facts = current_facts(second)
        assert len(facts) == 1
        assert facts[0]["fact_id"] == result.fact_id
        assert facts[0]["object_label"] == "Python 3.12"
        assert verify_chain(second) == (True, None)
        row = second.execute("SELECT COUNT(*) AS n FROM events").fetchone()
        assert int(row["n"]) > 0
    finally:
        second.close()
