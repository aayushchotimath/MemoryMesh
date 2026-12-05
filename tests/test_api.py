"""Web API handlers: the contracts the React app relies on, over a seeded Atlas DB."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from memorymesh import api
from memorymesh.db import connect
from memorymesh.demo_data import seed_atlas


def req(query: dict | None = None, path: dict | None = None):
    # The handlers only read query_params and path_params.
    return SimpleNamespace(query_params=query or {}, path_params=path or {})


@pytest.fixture()
def atlas(db_file):
    seed_atlas(db_file, "atlas", reset=True)
    c = connect(db_file)
    yield c
    c.close()


def test_projects_and_overview(atlas):
    projects = api.projects(atlas, req(), {})["projects"]
    atlas_row = next(p for p in projects if p["project_id"] == "atlas")
    assert atlas_row["kind"] == "knowledge"
    ov = api.overview(atlas, req({"project": "atlas"}), {})
    assert ov["chain_verified"] is True
    assert ov["stats"]["conflicts_open"] == 1


def test_graph_is_bounded_and_time_aware(atlas):
    g = api.graph_view(atlas, req({"project": "atlas", "max_nodes": "10"}), {})
    assert g["nodes"] and len(g["nodes"]) <= 10
    assert {"total_nodes", "truncated", "entity_types", "predicates"} <= g.keys()
    past = api.graph_view(atlas, req({"project": "atlas", "mode": "as_of", "date": "2026-10-05"}), {})
    labels = {n["data"]["label"] for n in past["nodes"]}
    assert "Python 3.12" not in labels  # not true yet on 5 Oct


def test_ask_knowledge_cites_and_refuses(atlas):
    hit = api.ask(atlas, req(), {"project": "atlas", "question": "What Python version does the production backend use?"})
    assert hit["kind"] == "knowledge" and hit["facts"] and not hit["insufficient_evidence"]
    with pytest.raises(api.ApiError):
        api.ask(atlas, req(), {"project": "atlas", "question": "  "})


def test_conflict_defer_then_resolve(atlas):
    conflict = api.conflicts(atlas, req({"project": "atlas"}), {})["conflicts"][0]
    cid = conflict["conflict_id"]
    api.conflict_defer(atlas, req(path={"conflict_id": cid}), {"rationale": "waiting"})
    assert api.conflicts(atlas, req({"project": "atlas"}), {})["conflicts"][0]["status"] == "open"
    winner = conflict["recommended_fact_id"] or conflict["members"][0]["fact_id"]
    api.conflict_resolve(atlas, req(path={"conflict_id": cid}), {"winner_fact_id": winner, "rationale": "ADR wins"})
    assert api.conflicts(atlas, req({"project": "atlas"}), {})["conflicts"] == []
    closed = api.conflicts(atlas, req({"project": "atlas", "status": "closed"}), {})["conflicts"]
    assert closed[0]["winner_fact_id"] == winner
    assert api.events(atlas, req({"project": "atlas"}), {})["chain_verified"] is True


def test_claim_without_source_is_rejected(atlas):
    out = api.claim(
        atlas,
        req(),
        {
            "project": "atlas",
            "claim": {
                "subject": "backend",
                "subject_type": "service",
                "predicate": "uses_runtime",
                "object": "Python 3.13",
                "valid_from": "2026-11-01",
                "scope": {"env": "production"},
                "evidence": [],
            },
        },
    )
    assert out["outcome"] == "REJECT"


def test_snapshot_separates_valid_and_transaction_time(atlas):
    snap = api.snapshot(atlas, req({"project": "atlas", "date": "2026-10-13"}), {})
    assert {"as_of", "as_known"} <= snap.keys()
    with pytest.raises(api.ApiError):
        api.snapshot(atlas, req({"project": "atlas"}), {})
