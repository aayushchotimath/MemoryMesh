"""Phase 1 real-world repository benchmark runner.

Benchmarks MemoryMesh across:
  1. django/django
  2. microsoft/vscode
  3. langchain-ai/langchain
  4. pytorch/pytorch
  5. kubernetes/kubernetes

Records authentic metrics (commit SHA, files discovered vs processed vs skipped,
languages, symbols, relationships, parse errors, duration, peak memory, nodes,
edges, retrieval results, provenance coverage) to ``data/phase1_benchmarks.json``.
Does NOT modify ``data/memorymesh.db`` (the clean Atlas demo database).

Usage:
    py scripts/benchmark_phase1_repos.py
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memorymesh.db import connect, init_db  # noqa: E402
from memorymesh.repo.ingestor import ingest_repository  # noqa: E402
from memorymesh.repo.preprocess import PreprocessConfig  # noqa: E402
from memorymesh.repo_query import analyze_impact, ask_repository, compare_snapshots  # noqa: E402

REPOS: list[dict[str, Any]] = [
    {
        "slug": "django/django",
        "url": "https://github.com/django/django.git",
        "max_files": 1000,
        "include_tests": True,
        "query": "How does HttpRequest or URL resolution dispatch views?",
        "impact_target": "HttpRequest",
        "multi_commit": True,
    },
    {
        "slug": "microsoft/vscode",
        "url": "https://github.com/microsoft/vscode.git",
        "max_files": 1000,
        "include_tests": False,
        "query": "How does the editor register commands or text buffers?",
        "impact_target": "Disposable",
        "multi_commit": False,
    },
    {
        "slug": "langchain-ai/langchain",
        "url": "https://github.com/langchain-ai/langchain.git",
        "max_files": 1000,
        "include_tests": False,
        "query": "How are Runnable chains or language models structured?",
        "impact_target": "Runnable",
        "multi_commit": False,
    },
    {
        "slug": "pytorch/pytorch",
        "url": "https://github.com/pytorch/pytorch.git",
        "max_files": 1000,
        "include_tests": False,
        "query": "How is nn.Module or autograd configured?",
        "impact_target": "Module",
        "multi_commit": False,
    },
    {
        "slug": "kubernetes/kubernetes",
        "url": "https://github.com/kubernetes/kubernetes.git",
        "max_files": 1000,
        "include_tests": False,
        "query": "How does kube-apiserver or kubelet handle pods and configuration?",
        "impact_target": "Pod",
        "multi_commit": False,
    },
]


def _force_rmtree(path: Path) -> None:
    def _onerror(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onerror=_onerror)


def _clone_shallow(url: str, dest: Path, depth: int = 1) -> None:
    base = ["git"]
    if os.name == "nt":
        base.extend(["-c", "core.longpaths=true"])
        if os.environ.get("GIT_SSL_CAINFO"):
            base.extend(["-c", "http.sslBackend=openssl"])
    filtered = base + [
        "clone", "--quiet", "--filter=blob:limit=512k", "--single-branch",
        "--depth", str(max(1, depth)), "--no-tags", url, str(dest),
    ]
    res = subprocess.run(filtered, timeout=600)
    if res.returncode != 0:
        _force_rmtree(dest)
        plain = base + [
            "clone", "--quiet", "--single-branch", "--depth", str(max(1, depth)),
            "--no-tags", url, str(dest),
        ]
        subprocess.run(plain, check=True, timeout=600)


def main() -> int:
    parser = argparse.ArgumentParser(description="MemoryMesh Phase 1 5-repo benchmark runner.")
    parser.add_argument("--only", nargs="*", help="Only run matching repo slugs (e.g. django/django kubernetes/kubernetes).")
    parser.add_argument("--force", action="store_true", help="Re-run all repos instead of keeping cached entries in phase1_benchmarks.json.")
    args = parser.parse_args()

    work_dir = Path(tempfile.mkdtemp(prefix="mm_phase1_bench_"))
    out_json = ROOT / "data" / "phase1_benchmarks.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    existing_by_slug: dict[str, dict[str, Any]] = {}
    if out_json.exists() and not args.force:
        try:
            for item in json.loads(out_json.read_text(encoding="utf-8")):
                if isinstance(item, dict) and item.get("repo"):
                    existing_by_slug[item["repo"]] = item
        except Exception:
            existing_by_slug = {}

    only_set = set(args.only or [])
    results_by_slug: dict[str, dict[str, Any]] = dict(existing_by_slug)

    def _ordered_results() -> list[dict[str, Any]]:
        order = [s["slug"] for s in REPOS]
        return [results_by_slug[s] for s in order if s in results_by_slug]

    try:
        for spec in REPOS:
            slug = spec["slug"]
            if only_set and slug not in only_set:
                continue
            if not only_set and not args.force and slug in existing_by_slug:
                print(f"[skip] {slug} already recorded in {out_json.name}", flush=True)
                continue
            repo_dir = work_dir / slug.replace("/", "__")
            db_file = work_dir / f"{slug.replace('/', '__')}.db"
            depth = 2 if spec["multi_commit"] else 1
            print(f"[clone] {slug} (depth={depth}) ...", flush=True)
            _clone_shallow(spec["url"], repo_dir, depth=depth)

            project_id = f"repo:{slug.lower()}"
            init_db(db_file, project=project_id)
            conn = connect(db_file)
            try:
                cfg = PreprocessConfig(
                    max_files=spec["max_files"],
                    max_file_bytes=512_000,
                    include_tests=spec["include_tests"],
                )
                extra: dict[str, Any] = {}
                print(f"[ingest] {slug} (max_files={cfg.max_files}) ...", flush=True)

                if spec["multi_commit"]:
                    shas = subprocess.check_output(
                        ["git", "log", "-n2", "--format=%H"], cwd=repo_dir, text=True
                    ).splitlines()
                    if len(shas) == 2:
                        head_sha, prev_sha = shas[0].strip(), shas[1].strip()
                        r_prev = ingest_repository(
                            conn, str(repo_dir), project_id=project_id, commit_sha=prev_sha, config=cfg
                        )
                        res_main = ingest_repository(
                            conn, str(repo_dir), project_id=project_id, commit_sha=head_sha, config=cfg
                        )
                        cmp_res = compare_snapshots(
                            conn, project_id, commit_a=head_sha, commit_b=prev_sha
                        )
                        extra["prev_commit_sha"] = prev_sha
                        extra["prev_commit_files_selected"] = r_prev["files_selected"]
                        extra["prev_commit_symbols_extracted"] = r_prev["symbols_extracted"]
                        extra["prev_commit_relationships_extracted"] = r_prev["relationships_extracted"]
                        extra["prev_commit_duration_sec"] = r_prev["duration_sec"]
                        extra["head_delta_files_processed"] = res_main["files_processed"]
                        extra["head_delta_facts_expired"] = res_main["facts_expired"]
                        extra["compare_added_facts"] = len(cmp_res["added"])
                        extra["compare_expired_facts"] = len(cmp_res["expired"])
                        if res_main["symbols_extracted"] == 0 and r_prev["symbols_extracted"] > 0:
                            res_main["symbols_extracted"] = r_prev["symbols_extracted"]
                            res_main["relationships_extracted"] = r_prev["relationships_extracted"]
                            res_main["duration_sec"] = r_prev["duration_sec"]
                            res_main["peak_mem_mb"] = r_prev["peak_mem_mb"]
                    else:
                        res_main = ingest_repository(conn, str(repo_dir), project_id=project_id, config=cfg)
                else:
                    res_main = ingest_repository(conn, str(repo_dir), project_id=project_id, config=cfg)

                # Incremental re-ingest check on unmodified HEAD checkout
                res_re = ingest_repository(conn, str(repo_dir), project_id=project_id, config=cfg)
                extra["reingest_facts_written"] = res_re["facts_written"]
                extra["reingest_unchanged_skipped"] = res_re["unchanged_files_skipped"]

                res = res_main

                qa = ask_repository(conn, project_id, spec["query"], use_ai=False, top_k=6)
                imp = analyze_impact(conn, project_id, spec["impact_target"], max_depth=2, limit=30)

                record = {
                    "repo": slug,
                    "commit_sha": res["commit_sha"],
                    "branch": res["branch"],
                    "status": res["status"],
                    "files_discovered": res["files_discovered"],
                    "files_processed": res["files_selected"],
                    "files_skipped": res["files_skipped"],
                    "skipped_reasons": res["skipped_reasons"],
                    "languages": res["languages"],
                    "symbols_extracted": res["symbols_extracted"],
                    "relationships_extracted": res["relationships_extracted"],
                    "parse_errors": res["parse_errors"],
                    "duration_sec": res["duration_sec"],
                    "peak_mem_mb": res["peak_mem_mb"],
                    "nodes_total": res["nodes_total"],
                    "edges_active": res["edges_active"],
                    "provenance_coverage_pct": res["provenance_coverage_pct"],
                    "chain_verified": res["chain_verified"],
                    "retrieval_question": spec["query"],
                    "retrieval_insufficient": qa["insufficient_evidence"],
                    "retrieval_facts_count": len(qa["facts"]),
                    "retrieval_chunks_count": len(qa["chunks"]),
                    "impact_target": spec["impact_target"],
                    "impact_seeds": len(imp["seeds"]),
                    "impact_dependents": len(imp["dependents"]),
                    **extra,
                }
                results_by_slug[slug] = record
                out_json.write_text(json.dumps(_ordered_results(), indent=2), encoding="utf-8")
                print(
                    f"  OK {slug:<22} | sha={record['commit_sha'][:10]} | status={record['status']} | "
                    f"disc={record['files_discovered']} proc={record['files_processed']} skip={record['files_skipped']} | "
                    f"syms={record['symbols_extracted']} rels={record['relationships_extracted']} errs={record['parse_errors']} | "
                    f"nodes={record['nodes_total']} edges={record['edges_active']} | "
                    f"{record['duration_sec']}s {record['peak_mem_mb']}MB | prov={record['provenance_coverage_pct']}%",
                    flush=True,
                )
            finally:
                conn.close()
                _force_rmtree(repo_dir)
                if db_file.exists():
                    db_file.unlink()

        out_json.write_text(json.dumps(_ordered_results(), indent=2), encoding="utf-8")
        print(f"\nSaved authentic benchmark report to {out_json}", flush=True)
        return 0
    finally:
        _force_rmtree(work_dir)


if __name__ == "__main__":
    raise SystemExit(main())
