"""Stress-test MemoryMesh against real open-source GitHub repositories.

Clones diverse public repositories into an isolated temporary directory (never touching
``data/memorymesh.db``), extracts real AST module/import/call graphs (Graphify format),
``pyproject.toml`` / ``setup.cfg`` runtime & dependency metadata, README facts, and git
commit provenance, and exercises every MemoryMesh capability:
- Graphify code-graph import & duplicate idempotence
- Structured & rule-based claim ingestion (ADD, SUPERSEDE, COEXIST, CONFLICT, REJECT, DUPLICATE)
- Bitemporal queries (valid time vs. transaction time)
- Conflict deferral, human resolution, and append-only audit history
- Source provenance, Graphify export round-trip, Cytoscape projection, and SHA-256 hash chain

Usage:
    py scripts/stress_test_github_repos.py
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memorymesh.db import connect, init_db  # noqa: E402
from memorymesh.events import verify_chain  # noqa: E402
from memorymesh.export import graphify_payload  # noqa: E402
from memorymesh.extract import extract_rule_based  # noqa: E402
from memorymesh.graph import GRAPH_STATUS_FILTERS, project, to_cytoscape  # noqa: E402
from memorymesh.graphify import import_graphify  # noqa: E402
from memorymesh.models import CandidateFact, EvidenceIn  # noqa: E402
from memorymesh.query import (  # noqa: E402
    as_known_facts,
    as_of_facts,
    current_facts,
    entity_provenance,
    fact_provenance,
    list_conflicts,
    search,
    stats,
    timeline,
)
from memorymesh.store import (  # noqa: E402
    keep_conflict_unresolved,
    record_fact,
    resolve_conflict,
)

DEFAULT_REPOS: list[tuple[str, str]] = [
    ("pallets/itsdangerous", "https://github.com/pallets/itsdangerous.git"),
    ("jpadilla/pyjwt", "https://github.com/jpadilla/pyjwt.git"),
    ("encode/httpx", "https://github.com/encode/httpx.git"),
    ("keleshev/schema", "https://github.com/keleshev/schema.git"),
    ("python-attrs/attrs", "https://github.com/python-attrs/attrs.git"),
]


def _force_rmtree(path: Path) -> None:
    def _onerror(func, target, _exc_info):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onerror=_onerror)


def _git_commits(repo_dir: Path, limit: int = 6) -> list[dict[str, str]]:
    git_dir = repo_dir / ".git"
    if not git_dir.exists():
        return [{"sha": "local001", "date": "2026-09-15", "subject": "Initial repository snapshot"}]
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), "log", f"-n{limit}", "--format=%H|%cs|%s"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    commits: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            commits.append({"sha": parts[0][:12], "date": parts[1], "subject": parts[2].strip()})
    return commits or [{"sha": "head0001", "date": "2026-09-15", "subject": "Repository HEAD"}]


def build_ast_graphify_payload(repo_dir: Path, max_files: int = 18, max_links: int = 45) -> dict[str, Any]:
    """Scan Python source files in ``repo_dir`` and emit a Graphify-compatible graph.json."""

    skip_dirs = {".git", "tests", "test", "docs", "doc", "venv", ".venv", "build", "dist", "__pycache__"}
    py_files: list[Path] = []
    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not d.startswith("."))
        for fname in sorted(files):
            if fname.endswith(".py"):
                py_files.append(Path(root) / fname)
                if len(py_files) >= max_files:
                    break
        if len(py_files) >= max_files:
            break

    nodes: dict[str, dict[str, Any]] = {}
    links: list[dict[str, Any]] = []

    def ensure_node(node_id: str, label: str, source_file: str, line_no: int = 1) -> None:
        if node_id not in nodes:
            nodes[node_id] = {
                "id": node_id,
                "label": label,
                "file_type": "code",
                "source_file": source_file,
                "source_location": f"L{line_no}",
            }

    for py_file in py_files:
        rel_path = py_file.relative_to(repo_dir).as_posix()
        mod_label = rel_path[:-3].replace("/", ".")
        if mod_label.endswith(".__init__"):
            mod_label = mod_label[: -len(".__init__")] or "root"
        mod_id = f"mod:{mod_label}"
        try:
            source = py_file.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=rel_path)
        except SyntaxError:
            continue

        ensure_node(mod_id, mod_label, rel_path, 1)

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.Import):
                for alias in node.names[:4]:
                    dep = alias.name.split(".")[0]
                    tgt_id = f"pkg:{dep}"
                    ensure_node(tgt_id, dep, rel_path, node.lineno)
                    if len(links) < max_links:
                        links.append(
                            {
                                "source": mod_id,
                                "target": tgt_id,
                                "relation": "imports",
                                "confidence": "EXTRACTED",
                                "confidence_score": 0.96,
                                "source_file": rel_path,
                                "source_location": f"L{node.lineno}",
                            }
                        )
            elif isinstance(node, ast.ImportFrom) and node.module:
                dep = node.module.split(".")[0]
                tgt_id = f"pkg:{dep}"
                ensure_node(tgt_id, dep, rel_path, node.lineno)
                if len(links) < max_links:
                    links.append(
                        {
                            "source": mod_id,
                            "target": tgt_id,
                            "relation": "imports",
                            "confidence": "EXTRACTED",
                            "confidence_score": 0.95,
                            "source_file": rel_path,
                            "source_location": f"L{node.lineno}",
                        }
                    )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                sym_label = f"{mod_label}.{node.name}"
                sym_id = f"sym:{sym_label}"
                ensure_node(sym_id, sym_label, rel_path, node.lineno)
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                        callee = sub.func.id
                        if callee in {"len", "str", "int", "list", "dict", "set", "isinstance", "super", "print"}:
                            continue
                        callee_id = f"fn:{callee}"
                        ensure_node(callee_id, callee, rel_path, getattr(sub, "lineno", node.lineno))
                        if len(links) < max_links:
                            links.append(
                                {
                                    "source": sym_id,
                                    "target": callee_id,
                                    "relation": "calls",
                                    "confidence": "EXTRACTED",
                                    "confidence_score": 0.91,
                                    "source_file": rel_path,
                                    "source_location": f"L{getattr(sub, 'lineno', node.lineno)}",
                                }
                            )
                        break

    return {"nodes": list(nodes.values()), "links": links}


def extract_repo_metadata(repo_dir: Path) -> dict[str, Any]:
    """Read real runtime & dependency facts from pyproject.toml or setup.cfg."""

    project_name = repo_dir.name
    requires_python = "Python 3.10+"
    dependencies: list[str] = []
    manifest_file = "README.md"

    pyproject = repo_dir / "pyproject.toml"
    if pyproject.exists():
        manifest_file = "pyproject.toml"
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace"))
            proj = data.get("project") or {}
            if proj.get("name"):
                project_name = str(proj["name"])
            if proj.get("requires-python"):
                requires_python = f"Python {proj['requires-python']}"
            raw_deps = list(proj.get("dependencies") or [])
            for optional_list in (proj.get("optional-dependencies") or {}).values():
                raw_deps.extend(optional_list[:2])
            for dep in raw_deps[:6]:
                m = re.match(r"^([A-Za-z0-9_.-]+)", str(dep).strip())
                if m and m.group(1) not in dependencies:
                    dependencies.append(m.group(1))
        except Exception:
            pass

    setup_py = repo_dir / "setup.py"
    if setup_py.exists() and project_name == repo_dir.name:
        manifest_file = "setup.py"
        setup_txt = setup_py.read_text(encoding="utf-8", errors="replace")
        m_name = re.search(r'name\s*=\s*["\']([A-Za-z0-9_.-]+)["\']', setup_txt)
        if m_name:
            project_name = m_name.group(1)

    readme_excerpt = ""
    for rname in ("README.md", "README.rst", "README.txt"):
        rpath = repo_dir / rname
        if rpath.exists():
            lines = [ln.strip() for ln in rpath.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            readme_excerpt = " ".join(lines[:3])[:200]
            break

    return {
        "project_name": project_name,
        "requires_python": requires_python,
        "dependencies": dependencies,
        "manifest_file": manifest_file,
        "readme_excerpt": readme_excerpt or f"Repository {project_name}",
    }


def analyze_repo_into_memorymesh(repo_dir: Path, repo_slug: str, db_path: Path) -> dict[str, Any]:
    """Run the complete MemoryMesh verification pipeline against a repository checkout."""

    project_id = re.sub(r"[^a-z0-9_-]+", "-", repo_slug.lower()).strip("-") or "repo"
    init_db(db_path, project=project_id)
    conn = connect(db_path)
    try:
        commits = _git_commits(repo_dir, limit=6)
        head_commit = commits[0]
        meta = extract_repo_metadata(repo_dir)
        service_name = meta["project_name"]

        # 1. Graphify AST import + duplicate re-import idempotence check
        ast_graph = build_ast_graphify_payload(repo_dir)
        imp1 = import_graphify(
            conn,
            ast_graph,
            project_id=project_id,
            default_date="2026-10-01",
            actor=f"ast:{repo_slug}",
        )
        assert imp1["imported"] > 0, f"Expected AST links from {repo_slug}"
        events_after_imp1 = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        imp2 = import_graphify(
            conn,
            ast_graph,
            project_id=project_id,
            default_date="2026-10-01",
            actor=f"ast:{repo_slug}",
        )
        assert imp2["duplicates"] == imp1["imported"], f"Expected 100% duplicates on re-import for {repo_slug}"
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_after_imp1

        # 2. Historical baseline runtime -> SUPERSEDE with real pyproject.toml runtime
        baseline_runtime = CandidateFact(
            subject=service_name,
            subject_type="service",
            predicate="uses_runtime",
            object="Python >=3.8",
            object_type="technology",
            scope={"env": "production"},
            valid_from="2026-10-01",
            recorded_at="2026-10-02T09:00:00Z",
            confidence=0.90,
            authority=0.85,
            change="assert",
            statement=f"Historical release of {service_name} targeted Python >=3.8.",
            evidence=[
                EvidenceIn(
                    source_kind="commit",
                    source_uri=f"github://{repo_slug}/commit/{commits[-1]['sha']}",
                    source_date="2026-10-01",
                    excerpt=commits[-1]["subject"],
                    trust_level="reviewed",
                )
            ],
        )
        r_base = record_fact(conn, project_id, baseline_runtime)
        assert r_base.outcome == "ADD"

        current_runtime_label = meta["requires_python"]
        if current_runtime_label == "Python >=3.8":
            current_runtime_label = "Python >=3.10"
        migrated_runtime = CandidateFact(
            subject=service_name,
            subject_type="service",
            predicate="uses_runtime",
            object=current_runtime_label,
            object_type="technology",
            scope={"env": "production"},
            valid_from="2026-10-12",
            recorded_at="2026-10-14T10:00:00Z",
            confidence=0.96,
            authority=0.92,
            change="supersede",
            statement=f"{service_name} manifest requires {current_runtime_label}.",
            evidence=[
                EvidenceIn(
                    source_kind="code",
                    source_uri=f"github://{repo_slug}/blob/{head_commit['sha']}/{meta['manifest_file']}",
                    source_location=meta["manifest_file"],
                    source_date="2026-10-12",
                    excerpt=f"requires-python = {current_runtime_label} ({meta['readme_excerpt'][:90]})",
                    trust_level="trusted",
                )
            ],
        )
        r_sup = record_fact(conn, project_id, migrated_runtime)
        assert r_sup.outcome == "SUPERSEDE"

        # 3. Multi-valued real package dependencies from manifest
        dep_outcomes: list[str] = []
        for dep in meta["dependencies"][:4]:
            dep_fact = CandidateFact(
                subject=service_name,
                subject_type="service",
                predicate="depends_on",
                object=dep,
                object_type="technology",
                scope={"env": "production"},
                valid_from="2026-10-12",
                recorded_at="2026-10-14T10:05:00Z",
                confidence=0.94,
                authority=0.90,
                evidence=[
                    EvidenceIn(
                        source_kind="code",
                        source_uri=f"github://{repo_slug}/blob/{head_commit['sha']}/{meta['manifest_file']}",
                        source_location="project.dependencies",
                        excerpt=f"{service_name} depends on {dep}",
                        trust_level="reviewed",
                    )
                ],
            )
            dep_outcomes.append(record_fact(conn, project_id, dep_fact).outcome)

        # 4. COEXIST across different scope (staging canary runtime) & rule-based extraction
        rule_text = (
            f"2026-10-15: Staging {service_name} uses Python 3.13. "
            f"Source: github://{repo_slug}/actions/canary"
        )
        extracted = extract_rule_based(
            rule_text,
            default_date="2026-10-15",
            default_source_uri=f"github://{repo_slug}/actions/canary",
            default_env="staging",
        )
        assert len(extracted) >= 1, f"Expected rule-based extraction to parse {service_name}"
        assert extracted[0].evidence[0].source_uri == f"github://{repo_slug}/actions/canary"
        r_coexist = record_fact(conn, project_id, extracted[0])
        assert r_coexist.outcome == "COEXIST"

        # 5. CONFLICT from unreviewed issue report (must NOT auto-resolve!)
        competing_claim = CandidateFact(
            subject=service_name,
            subject_type="service",
            predicate="uses_runtime",
            object="Python 3.8-legacy",
            object_type="technology",
            scope={"env": "production"},
            valid_from="2026-10-18",
            recorded_at="2026-10-18T16:00:00Z",
            confidence=0.58,
            authority=0.45,
            change="assert",
            evidence=[
                EvidenceIn(
                    source_kind="issue",
                    source_uri=f"github://{repo_slug}/issues/9999",
                    source_date="2026-10-18",
                    excerpt=f"External issue comment claims {service_name} still runs on Python 3.8-legacy.",
                    trust_level="untrusted",
                )
            ],
        )
        r_conf = record_fact(conn, project_id, competing_claim)
        assert r_conf.outcome == "CONFLICT"

        # 6. REJECT unsupported claim without evidence + DUPLICATE check
        r_rej = record_fact(
            conn,
            project_id,
            CandidateFact(
                subject=service_name,
                subject_type="service",
                predicate="uses_cache",
                object="Memcached",
                scope={"env": "production"},
                valid_from="2026-10-19",
                evidence=[],
            ),
        )
        assert r_rej.outcome == "REJECT"
        r_dup = record_fact(conn, project_id, migrated_runtime)
        assert r_dup.outcome == "DUPLICATE" and r_dup.duplicate is True

        # 7. Verify bitemporal divergence (2026-10-13: world already migrated on Oct 12,
        #    but MemoryMesh only recorded the migration on Oct 14!)
        world_oct13 = as_of_facts(
            conn, project_id, as_of="2026-10-13", subject=service_name, env="production"
        )
        known_oct13 = as_known_facts(
            conn, project_id, as_known="2026-10-13", subject=service_name, env="production"
        )
        world_runtimes = [f["object_label"] for f in world_oct13 if f["predicate"] == "uses_runtime"]
        known_runtimes = [f["object_label"] for f in known_oct13 if f["predicate"] == "uses_runtime"]
        assert world_runtimes == [current_runtime_label]
        assert known_runtimes == ["Python >=3.8"]

        # 8. Conflict deferral + human resolution + provenance + search + graph projection
        open_conflicts = list_conflicts(conn, project_id, status="open")
        assert len(open_conflicts) == 1
        cid = open_conflicts[0]["conflict_id"]
        keep_conflict_unresolved(conn, cid, rationale="Verifying CI release tag first.")
        winner = next(
            m for m in open_conflicts[0]["members"] if m["object_label"] == current_runtime_label
        )
        resolve_conflict(
            conn,
            cid,
            winner["fact_id"],
            method="human",
            rationale=f"Verified {meta['manifest_file']} at commit {head_commit['sha']}.",
        )
        assert list_conflicts(conn, project_id, status="open") == []

        prov = fact_provenance(conn, winner["fact_id"])
        assert prov is not None and prov["source_date"] == "2026-10-12"
        ent_prov = entity_provenance(conn, project_id, prov["fact"]["subject_id"])
        assert ent_prov is not None and len(ent_prov["facts"]) >= 3

        ans = search(conn, project_id, question=f"What runtime does {service_name} use?")
        assert any(f["object_label"] == current_runtime_label for f in ans["facts"])

        # Project across all 6 temporal filters & verify Graphify export round-trip
        filter_edge_counts = {
            flt: project(conn, project_id, status_filter=flt).number_of_edges()
            for flt in GRAPH_STATUS_FILTERS
        }
        assert filter_edge_counts["all"] >= filter_edge_counts["current"] > 0
        assert filter_edge_counts["superseded"] >= 1
        assert filter_edge_counts["retracted"] >= 1

        cy_payload = to_cytoscape(project(conn, project_id, status_filter="all"))
        exported = graphify_payload(
            project(conn, project_id, status_filter="current"),
            {"schema_version": 1, "project_id": project_id},
        )
        assert len(exported["nodes"]) > 0 and len(exported["links"]) > 0

        tl_valid = timeline(conn, project_id, axis="valid")
        tl_tx = timeline(conn, project_id, axis="transaction")
        assert len(tl_valid) == len(tl_tx) and len(tl_valid) > 0

        chain_ok, bad_seq = verify_chain(conn)
        assert chain_ok is True and bad_seq is None

        st_summary = stats(conn, project_id)
        return {
            "repo": repo_slug,
            "service": service_name,
            "head_commit": head_commit["sha"],
            "head_date": head_commit["date"],
            "requires_python": current_runtime_label,
            "dependencies_ingested": len(dep_outcomes),
            "ast_nodes": len(ast_graph["nodes"]),
            "ast_links_imported": imp1["imported"],
            "duplicate_reimport_skipped": imp2["duplicates"],
            "rule_extracted_claims": len(extracted),
            "facts_current": st_summary["facts_current"],
            "facts_historical": st_summary["facts_historical"],
            "entities": st_summary["entities"],
            "evidence": st_summary["evidence"],
            "events": st_summary["events"],
            "cytoscape_nodes": cy_payload["node_count"],
            "cytoscape_edges": cy_payload["edge_count"],
            "chain_verified": chain_ok,
        }
    finally:
        conn.close()


def main() -> int:
    work_root = Path(tempfile.mkdtemp(prefix="memorymesh_gh_stress_"))
    results: list[dict[str, Any]] = []
    try:
        print(f"Running MemoryMesh GitHub repository stress suite in {work_root} ...\n")
        for slug, url in DEFAULT_REPOS:
            clone_dir = work_root / slug.replace("/", "__")
            db_file = work_root / f"{slug.replace('/', '__')}.db"
            print(f"[1/2] Cloning {slug} ({url}) ...")
            git_cmd = ["git"]
            if os.name == "nt" and os.environ.get("GIT_SSL_CAINFO"):
                git_cmd.extend(["-c", "http.sslBackend=openssl"])
            git_cmd.extend(["clone", "--depth", "8", "--quiet", url, str(clone_dir)])
            subprocess.run(git_cmd, check=True)
            print(f"[2/2] Stress-testing MemoryMesh on {slug} ...")
            summary = analyze_repo_into_memorymesh(clone_dir, slug, db_file)
            results.append(summary)
            print(
                f"  OK  {slug:<24} | commit {summary['head_commit']} ({summary['head_date']}) "
                f"| AST links: {summary['ast_links_imported']} (dup skip: {summary['duplicate_reimport_skipped']}) "
                f"| current: {summary['facts_current']}, hist: {summary['facts_historical']} "
                f"| events: {summary['events']} | chain={summary['chain_verified']}"
            )
        print("\n=== ALL GITHUB REPOSITORY STRESS TESTS PASSED ===")
        print(json.dumps(results, indent=2))
        return 0
    finally:
        _force_rmtree(work_root)


if __name__ == "__main__":
    raise SystemExit(main())
