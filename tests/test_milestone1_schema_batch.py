from __future__ import annotations

import time

from memorymesh.db import SCHEMA_VERSION, connect, init_db, schema_versions
from memorymesh.events import verify_chain
from memorymesh.export import graphify_payload
from memorymesh.graph import NODE_COLORS, project_subgraph
from memorymesh.models import CandidateFact, EvidenceIn
from memorymesh.store import expire_facts, record_facts_batch


def test_schema_v2_tables_and_fts5(tmp_path):
    db_file = tmp_path / "v2.db"
    init_db(db_file, project="repo:test")
    conn = connect(db_file)
    try:
        assert schema_versions(conn) == [1, 2]
        assert SCHEMA_VERSION == 2
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
            ).fetchall()
        }
        for required in (
            "repositories",
            "repo_snapshots",
            "repo_file_cache",
            "code_chunks",
            "code_chunks_fts",
            "chunk_embeddings",
        ):
            assert required in tables
    finally:
        conn.close()


def test_structural_entities_do_not_fuzzy_merge_and_batch_is_fast_and_valid(tmp_path):
    db_file = tmp_path / "batch.db"
    init_db(db_file, project="repo:big")
    conn = connect(db_file)
    try:
        candidates = []
        # Include near-identical names (UserView vs UsersView) and 3,000 structural edges
        candidates.append(
            CandidateFact(
                subject="app.py::UserView",
                subject_type="class",
                predicate="inherits",
                object="BaseView",
                object_type="class",
                scope={"repo": "big"},
                valid_from="2026-11-01",
                confidence=0.95,
                authority=0.90,
                evidence=[
                    EvidenceIn(
                        source_kind="code",
                        source_uri="app.py",
                        source_location="L10-L30",
                        excerpt="class UserView(BaseView):",
                        trust_level="reviewed",
                    )
                ],
            )
        )
        candidates.append(
            CandidateFact(
                subject="app.py::UsersView",
                subject_type="class",
                predicate="inherits",
                object="BaseView",
                object_type="class",
                scope={"repo": "big"},
                valid_from="2026-11-01",
                confidence=0.95,
                authority=0.90,
                evidence=[
                    EvidenceIn(
                        source_kind="code",
                        source_uri="app.py",
                        source_location="L32-L50",
                        excerpt="class UsersView(BaseView):",
                        trust_level="reviewed",
                    )
                ],
            )
        )
        for i in range(2998):
            candidates.append(
                CandidateFact(
                    subject=f"pkg/mod_{i % 60}.py",
                    subject_type="file",
                    predicate="defines",
                    object=f"pkg/mod_{i % 60}.py::fn_{i}",
                    object_type="function",
                    scope={"repo": "big"},
                    valid_from="2026-11-01",
                    confidence=0.95,
                    authority=0.90,
                    evidence=[
                        EvidenceIn(
                            source_kind="code",
                            source_uri=f"pkg/mod_{i % 60}.py",
                            source_location=f"L{(i % 200) + 1}-L{(i % 200) + 8}",
                            excerpt=f"def fn_{i}(): pass",
                            trust_level="reviewed",
                        )
                    ],
                )
            )

        t0 = time.perf_counter()
        summary = record_facts_batch(conn, "repo:big", candidates, batch_size=2000)
        elapsed = time.perf_counter() - t0
        assert elapsed < 5.0, f"Batched 3000 facts took too long: {elapsed:.2f}s"
        assert summary["written"] == 3000
        assert summary["duplicates"] == 0
        assert verify_chain(conn) == (True, None)

        # UserView and UsersView must remain distinct class entities!
        classes = conn.execute(
            "SELECT label FROM entities WHERE project_id='repo:big' AND entity_type='class'"
        ).fetchall()
        labels = {row["label"] for row in classes}
        assert "app.py::UserView" in labels
        assert "app.py::UsersView" in labels

        # Re-ingesting exact same batch must be 100% DUPLICATE
        ev_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        dup_summary = record_facts_batch(conn, "repo:big", candidates, batch_size=2000)
        assert dup_summary["duplicates"] == 3000
        assert dup_summary["written"] == 0
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == ev_before

        # Lazy subgraph projection must bound output cleanly
        sub_res = project_subgraph(
            conn, "repo:big", max_nodes=40, max_edges=50, path_prefix="mod_1"
        )
        assert sub_res["truncated"] is True
        assert sub_res["graph"].number_of_nodes() <= 40
        assert sub_res["graph"].number_of_edges() <= 50

        # Graphify export must preserve source_location
        exported = graphify_payload(sub_res["graph"], {"schema_version": 1, "project_id": "repo:big"})
        assert any(link.get("source_location") for link in exported["links"])

        # Expiring facts closes them cleanly and preserves history + chain
        n_exp = expire_facts(conn, "repo:big", summary["fact_ids"][:5], valid_to="2026-11-05")
        assert n_exp == 5
        assert verify_chain(conn) == (True, None)
        assert set(NODE_COLORS) >= {
            "repository",
            "package",
            "directory",
            "file",
            "module",
            "class",
            "function",
            "method",
            "dependency",
            "configuration",
            "api_endpoint",
            "documentation",
            "commit",
            "service",
        }
    finally:
        conn.close()
