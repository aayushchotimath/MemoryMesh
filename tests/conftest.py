from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memorymesh.db import connect, init_db  # noqa: E402
from memorymesh.models import CandidateFact, EvidenceIn  # noqa: E402
from memorymesh.store import record_fact  # noqa: E402


@pytest.fixture()
def db_file(tmp_path: Path) -> Path:
    path = tmp_path / "memorymesh_test.db"
    init_db(path)
    return path


@pytest.fixture()
def conn(db_file: Path):
    connection = connect(db_file)
    try:
        yield connection
    finally:
        connection.close()


def make_candidate(
    subject: str = "backend",
    predicate: str = "uses_runtime",
    obj: str = "Python 3.10",
    valid_from: str = "2026-10-01",
    env: str = "production",
    change: str = "assert",
    evidence_uri: str = "test://source",
    confidence: float = 0.9,
    authority: float = 0.8,
    recorded_at: str | None = None,
    valid_to: str | None = None,
    with_evidence: bool = True,
    subject_type: str = "service",
    object_type: str = "technology",
) -> CandidateFact:
    evidence = (
        [
            EvidenceIn(
                source_kind="doc",
                source_uri=evidence_uri,
                source_location="test",
                excerpt=f"Test evidence for {subject} {predicate} {obj}",
                trust_level="reviewed",
            )
        ]
        if with_evidence
        else []
    )
    return CandidateFact(
        subject=subject,
        subject_type=subject_type,
        predicate=predicate,
        object=obj,
        object_type=object_type,
        scope={"env": env},
        valid_from=valid_from,
        valid_to=valid_to,
        confidence=confidence,
        authority=authority,
        change=change,
        statement=f"{subject} {predicate.replace('_', ' ')} {obj}.",
        evidence=evidence,
        recorded_at=recorded_at,
    )


@pytest.fixture()
def record(conn):
    def _record(**kwargs):
        candidate = make_candidate(**kwargs)
        result = record_fact(conn, "atlas", candidate)
        return result, candidate

    return _record
