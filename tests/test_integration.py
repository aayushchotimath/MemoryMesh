from __future__ import annotations

import json
from pathlib import Path

from memorymesh.db import connect, init_db
from memorymesh.demo_data import seed_demo
from memorymesh.events import verify_chain
from memorymesh.export import export_graph_json
from memorymesh.graph import project
from memorymesh.graphify import import_graphify
from memorymesh.query import current_facts, list_conflicts

ROOT = Path(__file__).resolve().parents[1]


def test_seed_is_idempotent(conn):
    first = seed_demo(conn)
    fact_count = len(current_facts(conn, include_historical=True))
    event_count_1 = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    ingest_count_1 = conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0]
    evidence_count_1 = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
    conflict_count_1 = conn.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0]

    second = seed_demo(conn)
    assert len(current_facts(conn, include_historical=True)) == fact_count
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == event_count_1
    assert conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0] == ingest_count_1
    assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == evidence_count_1
    assert conn.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0] == conflict_count_1

    assert first["counts"].get("CONFLICT") == 1
    assert second["counts"] == {"DUPLICATE": 7}
    assert second["written_counts"] == {}
    assert second["duplicates"] == 7
    assert verify_chain(conn) == (True, None)


def test_graph_export_is_graphify_compatible(conn, tmp_path):
    seed_demo(conn)
    target = tmp_path / "graph.json"
    payload = export_graph_json(conn, target)
    assert target.exists()
    loaded = json.loads(target.read_text(encoding="utf-8"))
    for key in ("directed", "multigraph", "graph", "nodes", "links", "hyperedges"):
        assert key in loaded
    assert loaded["graph"]["memorymesh"]["project_id"] == "atlas"
    assert loaded["graph"]["memorymesh"]["event_watermark"] > 0
    assert loaded["nodes"] and loaded["links"]
    assert all("file_type" in node for node in loaded["nodes"])
    assert all("relation" in link for link in loaded["links"])
    assert payload["graph"]["generator"] == "memorymesh"


def test_graphify_import_creates_coexisting_code_facts(tmp_path):
    path = tmp_path / "import.db"
    init_db(path, project="atlas-import")
    conn = connect(path)
    try:
        summary = import_graphify(
            conn,
            ROOT / "demo" / "graphify_sample.json",
            project_id="atlas-import",
            default_date="2026-10-25",
        )
        assert summary["imported"] == 4
        assert summary["counts"].get("ADD", 0) >= 2
        assert not list_conflicts(conn, project_id="atlas-import")
        facts = current_facts(conn, project_id="atlas-import")
        relations = {fact["predicate"] for fact in facts}
        assert {"uses_runtime", "uses_cache", "depends_on", "calls"} <= relations
        assert verify_chain(conn) == (True, None)
    finally:
        conn.close()


def test_projection_matches_export_counts(conn, tmp_path):
    seed_demo(conn)
    graph = project(conn)
    payload = export_graph_json(conn, tmp_path / "graph.json")
    assert graph.number_of_nodes() == len(payload["nodes"])
    assert graph.number_of_edges() == len(payload["links"])
