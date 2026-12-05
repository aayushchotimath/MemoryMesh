from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

from memorymesh.demo_data import seed_atlas, seed_demo
from memorymesh.events import verify_chain
from memorymesh.graph import GRAPH_STATUS_FILTERS, project, to_cytoscape
from memorymesh.graphify import import_graphify
from memorymesh.models import CandidateFact, EvidenceIn
from memorymesh.query import (
    as_known_facts,
    as_of_facts,
    conflict_events,
    current_facts,
    entity_provenance,
    fact_provenance,
    list_conflicts,
    search,
    timeline,
)
from memorymesh.store import keep_conflict_unresolved, record_fact, resolve_conflict

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Priority G: Duplicate ingestion integrity
# ---------------------------------------------------------------------------


def test_duplicate_ingestion_returns_explicit_duplicate_without_audit_noise(record, conn):
    first, candidate = record(valid_from="2026-10-01", obj="Python 3.10", evidence_uri="docs://adr-1")
    assert first.outcome == "ADD"
    events_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    ingest_before = conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0]

    dup = record_fact(conn, "atlas", candidate)
    assert dup.outcome == "DUPLICATE"
    assert dup.duplicate is True
    assert dup.fact_id == first.fact_id
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_before
    assert conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0] == ingest_before
    assert verify_chain(conn) == (True, None)


def test_duplicate_rejected_claim_returns_duplicate_noop(record, conn):
    first, candidate = record(with_evidence=False)
    assert first.outcome == "REJECT"
    events_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    ingest_before = conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0]

    second = record_fact(conn, "atlas", candidate)
    assert second.outcome == "DUPLICATE"
    assert second.duplicate is True
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_before
    assert conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0] == ingest_before


def test_same_value_different_valid_from_same_evidence_is_duplicate_not_add(record, conn):
    first, _ = record(valid_from="2026-10-01", obj="Python 3.12", evidence_uri="docs://adr-12")
    assert first.outcome == "ADD"
    events_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    ingest_before = conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0]

    # Same subject/predicate/object/evidence with a slightly different valid_from
    # does not attach new evidence and should return DUPLICATE without audit noise.
    second, _ = record(valid_from="2026-10-02", obj="Python 3.12", evidence_uri="docs://adr-12")
    assert second.outcome == "DUPLICATE"
    assert second.duplicate is True
    assert second.fact_id == first.fact_id
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_before
    assert conn.execute("SELECT COUNT(*) FROM ingest_results").fetchone()[0] == ingest_before


def test_new_corroborating_evidence_returns_add_and_increments_evidence(record, conn):
    first, _ = record(valid_from="2026-10-12", obj="Python 3.12", evidence_uri="docs://adr-12")
    assert first.outcome == "ADD"
    second, _ = record(
        valid_from="2026-10-12", obj="Python 3.12", evidence_uri="commit://abc1234"
    )
    assert second.outcome == "ADD"
    assert second.duplicate is False
    assert second.fact_id == first.fact_id
    assert second.evidence_count == 2


def test_reseed_after_conflict_resolution_is_duplicate_and_does_not_reopen(conn):
    seed_demo(conn)
    conflict = list_conflicts(conn)[0]
    winner = [m for m in conflict["members"] if m["object_label"] == "Python 3.12"][0]
    resolve_conflict(
        conn,
        conflict["conflict_id"],
        winner["fact_id"],
        method="human",
        rationale="Confirmed Python 3.12 migration.",
    )
    events_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    reseed = seed_demo(conn)
    assert reseed["counts"] == {"DUPLICATE": 7}
    assert reseed["written_counts"] == {}
    assert list_conflicts(conn, status="open") == []
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_before


def test_graphify_reimport_reports_duplicates(conn):
    first = import_graphify(conn, ROOT / "demo" / "graphify_sample.json", default_date="2026-10-25")
    assert first["counts"].get("ADD", 0) >= 2
    assert first["duplicates"] == 0
    events_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    second = import_graphify(conn, ROOT / "demo" / "graphify_sample.json", default_date="2026-10-25")
    assert second["counts"] == {"DUPLICATE": 4}
    assert second["duplicates"] == 4
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_before


def test_run_demo_no_reset_cli_reports_duplicates(tmp_path):
    db_file = tmp_path / "demo_cli.db"
    first = subprocess.run(
        [sys.executable, str(ROOT / "demo" / "run_demo.py"), "--db", str(db_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Outcomes: {'ADD': 2, 'SUPERSEDE': 2, 'COEXIST': 1, 'CONFLICT': 1, 'REJECT': 1}" in first.stdout

    second = subprocess.run(
        [sys.executable, str(ROOT / "demo" / "run_demo.py"), "--db", str(db_file), "--no-reset"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Outcomes: {'DUPLICATE': 7}" in second.stdout
    assert "Persisted writes: {} | Duplicates skipped: 7" in second.stdout
    assert "  ADD       " not in second.stdout
    assert "Hash chain verified: True" in second.stdout


# ---------------------------------------------------------------------------
# Priority B: Temporal Knowledge Graph filters & node/edge metadata
# ---------------------------------------------------------------------------


def test_graph_status_filters_and_cytoscape_metadata(conn):
    seed_demo(conn)
    counts = {}
    for status_key in GRAPH_STATUS_FILTERS:
        g = project(conn, status_filter=status_key)
        counts[status_key] = g.number_of_edges()
    assert counts["current"] == 4
    assert counts["historical"] == 2
    assert counts["superseded"] == 2
    assert counts["contested"] == 2
    assert counts["retracted"] == 0
    assert counts["all"] == 6

    cy_all = to_cytoscape(project(conn, status_filter="all"))
    styles = {edge["data"]["status"]: edge["data"]["line_style"] for edge in cy_all["edges"]}
    assert styles["contested"] == "dashed"
    assert styles["superseded"] == "dotted"
    assert styles["asserted"] == "solid"

    backend_node = next(n["data"] for n in cy_all["nodes"] if n["data"]["label"] == "backend")
    assert backend_node["contested"] is True
    assert len(backend_node["facts"]) >= 3
    assert len(backend_node["evidence"]) >= 3
    assert len(backend_node["history"]) >= 3

    ep = entity_provenance(conn, "atlas", backend_node["id"])
    assert ep is not None
    assert ep["entity"]["label"] == "backend"
    assert len(ep["current_facts"]) == 2
    assert len(ep["historical_facts"]) == 1
    assert len(ep["conflicts"]) == 1


# ---------------------------------------------------------------------------
# Priority C: Source provenance (honest source_date, competing history)
# ---------------------------------------------------------------------------


def test_provenance_does_not_fabricate_source_date_and_includes_competing_claims(conn):
    seed_demo(conn)
    # Seeded ADR-012 has an explicit source_date="2026-10-12" and competes with Slack 3.10.
    py312 = [
        f for f in current_facts(conn) if f["subject_label"] == "backend" and f["object_label"] == "Python 3.12"
    ][0]
    prov = fact_provenance(conn, py312["fact_id"])
    assert prov is not None
    assert prov["source_date"] == "2026-10-12"
    assert prov["recorded_date"] == "2026-10-13"
    related_links = {item["fact_id"]: item["relation_to_fact"] for item in prov["related_history"]}
    assert any(role == "competing claim" for role in related_links.values())
    assert any(role == "same lineage" for role in related_links.values())

    # A claim ingested without an explicit source_date must preserve source_date=None.
    no_date = CandidateFact(
        subject="worker-new",
        predicate="uses_runtime",
        object="Python 3.12",
        valid_from="2026-10-25",
        recorded_at="2026-10-26T10:00:00Z",
        evidence=[
            EvidenceIn(
                source_kind="doc",
                source_uri="docs://undated-note",
                excerpt="Uses Python 3.12.",
                trust_level="reviewed",
            )
        ],
    )
    res = record_fact(conn, "atlas", no_date)
    undated_prov = fact_provenance(conn, res.fact_id)
    assert undated_prov is not None
    assert undated_prov["source_date"] is None
    assert undated_prov["sources"][0]["source_date"] is None
    assert undated_prov["recorded_date"] == "2026-10-26"


# ---------------------------------------------------------------------------
# Priority D: Conflict intelligence & non-auto-resolution
# ---------------------------------------------------------------------------


def test_conflict_intelligence_keep_unresolved_and_audit_history(conn):
    seed_demo(conn)
    conflict = list_conflicts(conn, status="open")[0]
    assert conflict["suggestion"]["winner_fact_id"] is not None
    assert "human confirmation is required" in conflict["suggestion"]["reason"].lower()
    assert len(conflict["decision_history"]) >= 1
    # Even though Python 3.12 has much higher confidence (0.95 vs 0.55), the conflict stays open.
    assert conflict["status"] == "open"

    deferred = keep_conflict_unresolved(
        conn, conflict["conflict_id"], rationale="Waiting for SRE confirmation."
    )
    assert deferred["status"] == "open"
    assert deferred["count"] == 1

    updated = list_conflicts(conn, status="open")[0]
    event_types = [ev["event_type"] for ev in updated["decision_history"]]
    assert "CONFLICT_OPENED" in event_types
    assert "CONFLICT_DEFERRED" in event_types

    winner = [m for m in updated["members"] if m["object_label"] == "Python 3.12"][0]
    resolve_conflict(
        conn,
        conflict["conflict_id"],
        winner["fact_id"],
        method="human",
        rationale="SRE confirmed Python 3.12.",
        actor="human:sre-lead",
    )
    resolved = list_conflicts(conn, status="resolved")[0]
    event_types_after = [ev["event_type"] for ev in resolved["decision_history"]]
    assert event_types_after == ["CONFLICT_OPENED", "CONFLICT_DEFERRED", "CONFLICT_RESOLVED"]
    assert len(conflict_events(conn, conflict["conflict_id"])) == 3
    assert verify_chain(conn) == (True, None)


# ---------------------------------------------------------------------------
# Priority E: Bitemporal divergence & historical integrity after newer writes
# ---------------------------------------------------------------------------


def test_bitemporal_divergence_and_historical_integrity_after_newer_claims(conn):
    seed_demo(conn)

    # 2026-10-12: migration occurred in world, but was not recorded until 2026-10-13.
    world_oct12 = as_of_facts(conn, as_of="2026-10-12", subject="backend")
    known_oct12 = as_known_facts(conn, as_known="2026-10-12", subject="backend")
    bitemp_oct12 = as_known_facts(conn, as_known="2026-10-12", as_of="2026-10-12", subject="backend")
    assert [f["object_label"] for f in world_oct12] == ["Python 3.12"]
    assert [f["object_label"] for f in known_oct12] == ["Python 3.10"]
    assert [f["object_label"] for f in bitemp_oct12] == ["Python 3.10"]

    # 2026-10-22: Valkey cutover occurred in world, recorded 2026-10-23.
    world_oct22 = as_of_facts(conn, as_of="2026-10-22", subject="cache")
    known_oct22 = as_known_facts(conn, as_known="2026-10-22", subject="cache")
    assert [f["object_label"] for f in world_oct22] == ["Valkey"]
    assert [f["object_label"] for f in known_oct22] == ["Redis"]

    # Resolve conflict AND ingest a brand-new migration to Python 3.13.
    conflict = list_conflicts(conn)[0]
    winner = [m for m in conflict["members"] if m["object_label"] == "Python 3.12"][0]
    resolve_conflict(conn, conflict["conflict_id"], winner["fact_id"], rationale="Confirmed 3.12")
    newer = CandidateFact(
        subject="backend",
        predicate="uses_runtime",
        object="Python 3.13",
        valid_from="2026-11-01",
        recorded_at="2026-11-01T10:00:00Z",
        change="supersede",
        evidence=[
            EvidenceIn(
                source_kind="doc",
                source_uri="docs/adr/ADR-030-python-313.md",
                source_date="2026-11-01",
                excerpt="Upgraded backend to Python 3.13.",
                trust_level="reviewed",
            )
        ],
    )
    res = record_fact(conn, "atlas", newer)
    assert res.outcome == "SUPERSEDE"

    # Historical queries before 2026-11-01 must remain completely accurate!
    assert [f["object_label"] for f in as_of_facts(conn, as_of="2026-10-05", subject="backend")] == [
        "Python 3.10"
    ]
    assert [f["object_label"] for f in as_of_facts(conn, as_of="2026-10-16", subject="backend")] == [
        "Python 3.12"
    ]
    assert [f["object_label"] for f in as_known_facts(conn, as_known="2026-10-16", subject="backend")] == [
        "Python 3.12"
    ]

    tx_timeline = timeline(
        conn, entity="backend", start="2026-10-13", end="2026-10-14", axis="transaction"
    )
    assert [f["object_label"] for f in tx_timeline] == ["Python 3.12"]

    hist_search = search(conn, question="What runtime does backend use?", as_of="2026-10-05")
    assert hist_search["facts"][0]["object_label"] == "Python 3.10"


# ---------------------------------------------------------------------------
# Priority A & End-to-End UI Regression Checks (Streamlit AppTest)
# ---------------------------------------------------------------------------


def _assert_clean_html_markdown(markdown_elements) -> None:
    """Ensure HTML markdown blocks have no blank or 4+-space indented lines (CommonMark code-block trap)."""

    for md in markdown_elements:
        text = md.value or ""
        stripped = text.lstrip()
        if stripped.startswith("<div") or stripped.startswith("<span"):
            for line in text.splitlines():
                assert line.strip(), f"Blank line inside HTML markdown block: {text[:120]}"
                assert not line.startswith("    "), (
                    f"4+-space indented line inside HTML markdown block: {line!r}"
                )


def test_streamlit_all_pages_and_css_consistency(tmp_path, monkeypatch):
    db_file = tmp_path / "ui_test.db"
    seed_atlas(db_file, reset=True)
    monkeypatch.setenv("MEMORYMESH_DB", str(db_file))

    app_text = (ROOT / "app.py").read_text(encoding="utf-8")
    graph_text = (ROOT / "src" / "memorymesh" / "graph.py").read_text(encoding="utf-8")
    assert "MemoryMeshHelvetica" in app_text
    assert "helvetica_font_faces_css" in app_text
    assert "Helvetica, Arial, sans-serif" in app_text
    assert "#ff4da6" in app_text
    assert "#ff4da6" in graph_text
    assert "#a371f7" not in app_text
    assert "#a371f7" not in graph_text
    assert "--violet" not in app_text
    assert "backdrop-filter" in app_text
    assert "mm-edge-frame" in app_text
    assert "closedNeighborhood" in app_text
    assert "#fff7f7" not in app_text
    assert "background:#ffffff" not in app_text
    assert "overflow:hidden" in app_text

    # 1. Overview (including conflict tabs & belief card HTML)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)

    # 2. Ingest Knowledge
    at.sidebar.radio[0].set_value("Ingest Knowledge").run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)

    # 3. Knowledge Graph across all status filters
    at.sidebar.radio[0].set_value("Knowledge Graph").run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)
    for status_key in GRAPH_STATUS_FILTERS:
        at.selectbox(key="graph_status_filter").set_value(status_key).run()
        assert not at.exception

    # 4. Memory Timeline (Valid & Transaction ordering + Bitemporal snapshot)
    at.sidebar.radio[0].set_value("Memory Timeline").run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)
    at.segmented_control(key="timeline_order").set_value("Transaction time").run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)

    # 5. Ask Memory (clicking an example triggers search immediately)
    at.sidebar.radio[0].set_value("Ask Memory").run()
    assert not at.exception
    at.button(key="ask_example_0").click().run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)
    assert any("Python 3.12" in md.value for md in at.markdown)

    # 6. Repository Intelligence
    at.sidebar.radio[0].set_value("Repository Intelligence").run()
    assert not at.exception
    _assert_clean_html_markdown(at.markdown)
