"""Incremental, parallel-parsed, temporal repository ingestion pipeline."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import stat
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from ..ai import EmbeddingProvider, default_embedding_provider, save_chunk_embeddings
from ..clock import utcnow_iso
from ..db import ensure_project
from ..events import verify_chain
from ..ids import stable_id
from ..models import CandidateFact, EvidenceIn
from ..store import expire_facts, record_facts_batch
from .docs_config import analyze_manifest_or_config, analyze_markdown_doc
from .git_connector import (
    RepoCheckout,
    diff_commits,
    prepare_repository,
    redact_secrets,
)
from .parsers import default_registry
from .parsers.base import FileParseResult, ParsedChunk, is_test_path
from .preprocess import FileEntry, PreprocessConfig, preprocess_repository


def _force_rmtree(path: Path) -> None:
    def _onerror(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onerror=_onerror)


def _register_repo(conn: sqlite3.Connection, checkout: RepoCheckout, project_id: str) -> str:
    now = utcnow_iso()
    repo_id = stable_id("repo", project_id, checkout.spec.slug)
    ensure_project(
        conn,
        project_id,
        name=checkout.spec.slug,
        root_path=checkout.spec.url or str(checkout.repo_dir),
    )
    meta_json = json.dumps(
        {
            "full_name": checkout.spec.slug,
            "branches": (checkout.metadata or {}).get("branches") or [],
            "stars": (checkout.metadata or {}).get("stars"),
            "language": (checkout.metadata or {}).get("language"),
            "description": (checkout.metadata or {}).get("description"),
        },
        ensure_ascii=False,
    )
    with conn:
        conn.execute(
            "INSERT INTO repositories(repo_id, project_id, source_kind, source_url, local_path, "
            "default_branch, active_branch, head_commit, metadata_json, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(repo_id) DO UPDATE SET active_branch=excluded.active_branch, "
            "head_commit=excluded.head_commit, metadata_json=excluded.metadata_json, updated_at=excluded.updated_at",
            (
                repo_id,
                project_id,
                checkout.spec.source_kind,
                checkout.spec.url,
                str(checkout.repo_dir) if checkout.spec.source_kind == "local" else None,
                (checkout.metadata or {}).get("default_branch") or checkout.branch,
                checkout.branch,
                checkout.commit_sha,
                meta_json,
                now,
                now,
            ),
        )
    return repo_id


def _parse_non_doc_file(
    entry: FileEntry,
    repo_slug: str,
    registry,
) -> FileParseResult:
    try:
        text = entry.abs_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return FileParseResult(
            file_path=entry.rel_path,
            language=entry.language,
            parser="io",
            parse_error=str(exc),
        )
    if entry.file_kind in {"manifest", "config"}:
        res = analyze_manifest_or_config(entry.rel_path, text, repo_slug)
        # settings.py or config python files can also hold AST facts
        if entry.language == "python":
            py_res = registry.get("python").parse(entry.rel_path, text, "python")
            res.symbols.extend(py_res.symbols)
            res.relations.extend(py_res.relations)
        return res
    parser = registry.get(entry.language)
    if not parser:
        return FileParseResult(
            file_path=entry.rel_path, language=entry.language, parser="none"
        )
    return parser.parse(entry.rel_path, text, entry.language)


def ingest_repository(
    conn: sqlite3.Connection,
    source: str,
    *,
    project_id: str | None = None,
    branch: str | None = None,
    commit_sha: str | None = None,
    token: str | None = None,
    config: PreprocessConfig | None = None,
    max_workers: int = 8,
    use_api_embeddings: bool = False,
    embedding_provider: EmbeddingProvider | None = None,
    progress_cb: Callable[[str, str, float], None] | None = None,
) -> dict[str, Any]:
    """Ingest a GitHub URL or local repository incrementally with bitemporal commit tracking."""

    def _emit(stage: str, msg: str, pct: float) -> None:
        if progress_cb:
            progress_cb(stage, msg, pct)

    cfg = config or PreprocessConfig()
    t0 = time.perf_counter()
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()

    checkout: RepoCheckout | None = None
    try:
        checkout = prepare_repository(
            source,
            branch=branch,
            commit_sha=commit_sha,
            token=token,
            depth=2,
            progress_cb=progress_cb,
        )
        pid = project_id or checkout.spec.project_id
        repo_id = _register_repo(conn, checkout, pid)
        snapshot_id = stable_id(
            "snap", pid, checkout.commit_sha, str(time.time_ns())
        )
        now_ts = utcnow_iso()
        commit_date = (checkout.commit_date or now_ts[:10])[:10]
        commit_short = checkout.commit_sha[:12]

        with conn:
            conn.execute(
                "INSERT INTO repo_snapshots(snapshot_id, repo_id, project_id, commit_sha, branch, "
                "commit_author, commit_date, commit_message, status, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running', ?)",
                (
                    snapshot_id,
                    repo_id,
                    pid,
                    checkout.commit_sha,
                    checkout.branch,
                    checkout.commit_author,
                    commit_date,
                    (checkout.commit_message or "")[:300],
                    now_ts,
                ),
            )

        _emit("preprocess", f"Scanning repository tree at {commit_short}", 0.24)
        prep = preprocess_repository(checkout.repo_dir, cfg)
        prev_snap = conn.execute(
            "SELECT commit_sha FROM repo_snapshots WHERE project_id=? AND status IN ('completed','partial') "
            "ORDER BY recorded_at DESC LIMIT 1",
            (pid,),
        ).fetchone()
        prev_commit_sha = prev_snap["commit_sha"] if prev_snap else None

        cached_rows = conn.execute(
            "SELECT file_path, content_hash, commit_sha, fact_ids_json, status FROM repo_file_cache WHERE project_id=?",
            (pid,),
        ).fetchall()
        cache_map: dict[str, dict[str, Any]] = {}
        for row in cached_rows:
            try:
                fids = json.loads(row["fact_ids_json"] or "[]")
            except json.JSONDecodeError:
                fids = []
            cache_map[row["file_path"]] = {
                "content_hash": row["content_hash"],
                "commit_sha": row["commit_sha"],
                "fact_ids": fids,
                "status": row["status"],
            }

        selected_paths = {e.rel_path for e in prep.files_selected}
        to_process: list[FileEntry] = []
        unchanged_count = 0
        modified_paths: set[str] = set()
        deleted_paths: set[str] = set()
        stale_fact_ids: list[str] = []

        for entry in prep.files_selected:
            cached = cache_map.get(entry.rel_path)
            if (
                cached
                and cached["status"] == "active"
                and cached["content_hash"] == entry.content_hash
            ):
                unchanged_count += 1
                continue
            if cached and cached["status"] == "active" and cached["content_hash"] != entry.content_hash:
                modified_paths.add(entry.rel_path)
                stale_fact_ids.extend(cached.get("fact_ids") or [])
            to_process.append(entry)

        if not prep.capped_by_limit:
            for old_path, cinfo in cache_map.items():
                if cinfo["status"] == "active" and old_path not in selected_paths:
                    deleted_paths.add(old_path)
                    stale_fact_ids.extend(cinfo.get("fact_ids") or [])
        elif prev_commit_sha and prev_commit_sha != checkout.commit_sha:
            for d in diff_commits(checkout.repo_dir, prev_commit_sha, checkout.commit_sha):
                if d["status"] == "D" and d["path"] in cache_map and cache_map[d["path"]]["status"] == "active":
                    deleted_paths.add(d["path"])
                    stale_fact_ids.extend(cache_map[d["path"]].get("fact_ids") or [])

        facts_expired = 0
        if stale_fact_ids:
            facts_expired = expire_facts(
                conn,
                pid,
                stale_fact_ids,
                valid_to=commit_date,
                actor=f"ingest:{checkout.spec.slug}",
                reason=f"Repository updated to commit {commit_short}",
                recorded_at=now_ts,
            )

        # Clean old chunks/cache for deleted or re-parsed files
        dirty_paths = deleted_paths | {e.rel_path for e in to_process}
        if dirty_paths:
            with conn:
                for dp in dirty_paths:
                    conn.execute(
                        "DELETE FROM code_chunks_fts WHERE project_id=? AND file_path=?",
                        (pid, dp),
                    )
                    conn.execute(
                        "DELETE FROM code_chunks WHERE project_id=? AND file_path=?",
                        (pid, dp),
                    )
                for dp in deleted_paths:
                    conn.execute(
                        "UPDATE repo_file_cache SET status='deleted', updated_at=? WHERE project_id=? AND file_path=?",
                        (now_ts, pid, dp),
                    )

        registry = default_registry()
        non_docs = [e for e in to_process if e.file_kind != "doc"]
        docs = [e for e in to_process if e.file_kind == "doc"]

        _emit("parse", f"Parsing {len(to_process)} changed/new file(s) ({unchanged_count} unchanged skipped)", 0.42)
        parse_results: dict[str, FileParseResult] = {}
        parse_errors: list[dict[str, str]] = []

        if non_docs:
            worker_n = max(1, min(max_workers, os.cpu_count() or 4, len(non_docs)))
            with ThreadPoolExecutor(max_workers=worker_n) as pool:
                for res in pool.map(
                    lambda ent: _parse_non_doc_file(ent, checkout.spec.slug, registry),
                    non_docs,
                ):
                    parse_results[res.file_path] = res
                    if res.parse_error:
                        parse_errors.append({"file": res.file_path, "error": res.parse_error})

        # Build known symbol index from existing entities + new parsed symbols
        known_symbols: dict[str, tuple[str, str]] = {}
        for row in conn.execute(
            "SELECT label, entity_type FROM entities WHERE project_id=? AND status='active'",
            (pid,),
        ).fetchall():
            lbl, etype = row["label"], row["entity_type"]
            known_symbols[lbl] = (lbl, etype)
            if "::" in lbl:
                short = lbl.split("::", 1)[1]
                known_symbols[short] = (lbl, etype)
        for entry in non_docs:
            known_symbols[entry.rel_path] = (entry.rel_path, "file")
            res = parse_results.get(entry.rel_path)
            if res:
                for sym in res.symbols:
                    known_symbols[sym.label] = (sym.label, sym.entity_type)
                    if "::" in sym.label:
                        known_symbols[sym.label.split("::", 1)[1]] = (sym.label, sym.entity_type)

        for doc_entry in docs:
            try:
                text = doc_entry.abs_path.read_text(encoding="utf-8", errors="replace")
                res = analyze_markdown_doc(doc_entry.rel_path, text, known_symbols)
                parse_results[doc_entry.rel_path] = res
            except OSError as exc:
                parse_errors.append({"file": doc_entry.rel_path, "error": str(exc)})

        _emit("graph", f"Recording facts & provenance in SQLite batch ledger", 0.68)
        candidates: list[CandidateFact] = []
        candidate_file_tags: list[str] = []
        all_chunks: list[tuple[ParsedChunk, str]] = []
        symbols_count = 0
        rels_count = 0
        commit_entity_label = f"{checkout.spec.slug}@{commit_short}"
        actor = f"ingest:{checkout.spec.slug}"

        # Connect repository -> top directories & packages on first ingest or changed dirs
        entry_by_path = {e.rel_path: e for e in to_process}
        seen_dir_links: set[str] = set()
        for entry in to_process:
            res = parse_results.get(entry.rel_path)
            if not res:
                continue
            symbols_count += len(res.symbols)
            rels_count += len(res.relations)
            for ch in res.chunks:
                all_chunks.append((ch, entry.content_hash))

            file_ev = EvidenceIn(
                source_kind="doc" if entry.file_kind == "doc" else "code",
                source_uri=entry.rel_path,
                source_location="L1",
                source_date=commit_date,
                content_hash=entry.content_hash,
                excerpt=f"{entry.language} {entry.file_kind} ({entry.size_bytes} bytes) at {commit_short}",
                trust_level="reviewed",
                extractor=res.parser,
                actor=actor,
                metadata={"commit_sha": checkout.commit_sha, "branch": checkout.branch},
            )

            top_dir = entry.rel_path.split("/", 1)[0] if "/" in entry.rel_path else "."
            if top_dir != "." and top_dir not in seen_dir_links:
                seen_dir_links.add(top_dir)
                candidates.append(
                    CandidateFact(
                        subject=checkout.spec.slug,
                        subject_type="repository",
                        predicate="contains",
                        object=top_dir,
                        object_type="directory",
                        scope={"repo": checkout.spec.slug},
                        valid_from=commit_date,
                        confidence=0.99,
                        authority=0.95,
                        statement=f"Repository {checkout.spec.slug} contains directory {top_dir}.",
                        evidence=[file_ev],
                        recorded_at=now_ts,
                        actor=actor,
                    )
                )
                candidate_file_tags.append(entry.rel_path)

            file_target_type = "documentation" if entry.file_kind == "doc" else ("configuration" if entry.file_kind == "config" else "file")
            parent_lbl = top_dir if top_dir != "." else checkout.spec.slug
            parent_type = "directory" if top_dir != "." else "repository"
            candidates.append(
                CandidateFact(
                    subject=parent_lbl,
                    subject_type=parent_type,
                    predicate="contains",
                    object=entry.rel_path,
                    object_type=file_target_type,
                    scope={"repo": checkout.spec.slug},
                    valid_from=commit_date,
                    confidence=0.99,
                    authority=0.95,
                    statement=f"{parent_lbl} contains {entry.rel_path}.",
                    evidence=[file_ev],
                    recorded_at=now_ts,
                    actor=actor,
                )
            )
            candidate_file_tags.append(entry.rel_path)

            if entry.rel_path in modified_paths or prev_commit_sha:
                candidates.append(
                    CandidateFact(
                        subject=entry.rel_path,
                        subject_type=file_target_type,
                        predicate="modified_by",
                        object=commit_entity_label,
                        object_type="commit",
                        scope={"repo": checkout.spec.slug},
                        valid_from=commit_date,
                        confidence=0.99,
                        authority=0.95,
                        statement=f"{entry.rel_path} tracked at commit {commit_short} by {checkout.commit_author}.",
                        evidence=[
                            EvidenceIn(
                                source_kind="commit",
                                source_uri=f"commit://{checkout.commit_sha}",
                                source_location=entry.rel_path,
                                source_date=commit_date,
                                excerpt=(checkout.commit_message or "")[:200],
                                trust_level="reviewed",
                                extractor="git-log",
                                actor=checkout.commit_author,
                            )
                        ],
                        recorded_at=now_ts,
                        actor=actor,
                    )
                )
                candidate_file_tags.append(entry.rel_path)

            for rel in res.relations:
                loc = f"L{rel.line_start}" if rel.line_start == rel.line_end else f"L{rel.line_start}-L{rel.line_end}"
                candidates.append(
                    CandidateFact(
                        subject=rel.source_label,
                        subject_type=rel.source_type,
                        predicate=rel.predicate,
                        object=rel.target_label,
                        object_type=rel.target_type,
                        scope={"repo": checkout.spec.slug},
                        valid_from=commit_date,
                        confidence=rel.confidence,
                        authority=0.90 if rel.tier == "EXTRACTED" else 0.72,
                        statement=f"{rel.source_label} {rel.predicate.replace('_', ' ')} {rel.target_label}.",
                        evidence=[
                            EvidenceIn(
                                source_kind="doc" if entry.file_kind == "doc" else "code",
                                source_uri=rel.file_path,
                                source_location=loc,
                                source_date=commit_date,
                                excerpt=rel.excerpt or None,
                                trust_level="reviewed" if rel.tier == "EXTRACTED" else "untrusted",
                                extractor=rel.parser,
                                actor=actor,
                                metadata={
                                    "commit_sha": checkout.commit_sha,
                                    "branch": checkout.branch,
                                    "tier": rel.tier,
                                },
                            )
                        ],
                        recorded_at=now_ts,
                        actor=actor,
                    )
                )
                candidate_file_tags.append(entry.rel_path)

        batch_summary = record_facts_batch(conn, pid, candidates, actor=actor, batch_size=8000)

        # Group created fact_ids per file_path for repo_file_cache
        file_fact_map: dict[str, list[str]] = {}
        for fp, fid in zip(candidate_file_tags, batch_summary.get("fact_ids") or []):
            file_fact_map.setdefault(fp, []).append(fid)

        # Index chunks into code_chunks & code_chunks_fts
        _emit("index", f"Indexing {len(all_chunks)} semantic code & doc chunks", 0.84)
        entity_lookup = {
            row["label"]: row["entity_id"]
            for row in conn.execute("SELECT entity_id, label FROM entities WHERE project_id=?", (pid,)).fetchall()
        }
        chunk_embed_rows: list[tuple[str, str]] = []
        with conn:
            for ch, ch_hash in all_chunks:
                cid = stable_id("chk", pid, ch.file_path, str(ch.start_line), ch.symbol_name)
                eid = entity_lookup.get(ch.symbol_name) or entity_lookup.get(ch.file_path)
                conn.execute(
                    "INSERT OR REPLACE INTO code_chunks(chunk_id, project_id, entity_id, file_path, "
                    "start_line, end_line, symbol_name, chunk_kind, language, content_hash, commit_sha, text, recorded_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        cid, pid, eid, ch.file_path, ch.start_line, ch.end_line,
                        ch.symbol_name, ch.chunk_kind, ch.language, ch_hash,
                        checkout.commit_sha, ch.text, now_ts,
                    ),
                )
                conn.execute(
                    "INSERT INTO code_chunks_fts(chunk_id, project_id, file_path, symbol_name, text) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (cid, pid, ch.file_path, ch.symbol_name, ch.text),
                )
                chunk_embed_rows.append((cid, f"{ch.file_path} {ch.symbol_name}\n{ch.text}"))

            for entry in to_process:
                res = parse_results.get(entry.rel_path)
                sym_n = len(res.symbols) if res else 0
                conn.execute(
                    "INSERT OR REPLACE INTO repo_file_cache(project_id, file_path, content_hash, commit_sha, "
                    "language, file_kind, size_bytes, symbol_count, fact_ids_json, status, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                    (
                        pid,
                        entry.rel_path,
                        entry.content_hash,
                        checkout.commit_sha,
                        entry.language,
                        entry.file_kind,
                        entry.size_bytes,
                        sym_n,
                        json.dumps(file_fact_map.get(entry.rel_path) or []),
                        now_ts,
                    ),
                )

        emb_provider = embedding_provider or default_embedding_provider(use_api=use_api_embeddings)
        if chunk_embed_rows:
            save_chunk_embeddings(conn, pid, chunk_embed_rows, emb_provider)

        # Compute totals, provenance coverage & finalize snapshot
        active_facts_n = conn.execute(
            "SELECT COUNT(*) AS n FROM facts WHERE project_id=? AND status IN ('asserted','confirmed','contested')",
            (pid,),
        ).fetchone()["n"]
        ev_backed_n = conn.execute(
            "SELECT COUNT(DISTINCT f.fact_id) AS n FROM facts f "
            "JOIN fact_evidence fe ON fe.fact_id=f.fact_id "
            "WHERE f.project_id=? AND f.status IN ('asserted','confirmed','contested')",
            (pid,),
        ).fetchone()["n"]
        provenance_cov = round((ev_backed_n / active_facts_n) * 100.0, 2) if active_facts_n else 100.0
        nodes_total = conn.execute(
            "SELECT COUNT(*) AS n FROM entities WHERE project_id=?", (pid,)
        ).fetchone()["n"]

        _, peak_bytes = tracemalloc.get_traced_memory()
        if not was_tracing:
            tracemalloc.stop()
        peak_mb = round(peak_bytes / (1024 * 1024), 2)
        duration_sec = round(time.perf_counter() - t0, 2)
        snap_status = "partial" if prep.capped_by_limit else "completed"

        summary_stats = {
            "languages": prep.languages,
            "packages": prep.packages,
            "skipped_reasons": prep.skipped_reasons,
            "unchanged_files_skipped": unchanged_count,
            "files_re_parsed": len(to_process),
            "files_modified": len(modified_paths),
            "files_deleted": len(deleted_paths),
            "facts_expired": facts_expired,
            "batch_written": batch_summary["written"],
            "batch_duplicates": batch_summary["duplicates"],
            "chunks_indexed": len(chunk_embed_rows),
            "provenance_coverage_pct": provenance_cov,
            "capped_by_limit": prep.capped_by_limit,
        }
        with conn:
            conn.execute(
                "UPDATE repo_snapshots SET status=?, files_discovered=?, files_processed=?, files_skipped=?, "
                "parse_errors=?, symbols_extracted=?, relationships_extracted=?, duration_sec=?, peak_mem_mb=?, "
                "limits_json=?, stats_json=? WHERE snapshot_id=?",
                (
                    snap_status,
                    prep.files_discovered,
                    len(prep.files_selected),
                    prep.files_skipped,
                    len(parse_errors),
                    symbols_count,
                    rels_count,
                    duration_sec,
                    peak_mb,
                    json.dumps({"max_files": cfg.max_files, "max_file_bytes": cfg.max_file_bytes}),
                    json.dumps(summary_stats, ensure_ascii=False),
                    snapshot_id,
                ),
            )

        chain_ok, bad_seq = verify_chain(conn)
        _emit("done", f"Completed {checkout.spec.slug} ({snap_status}) in {duration_sec}s", 1.0)
        return {
            "snapshot_id": snapshot_id,
            "repo_id": repo_id,
            "project_id": pid,
            "repo": checkout.spec.slug,
            "commit_sha": checkout.commit_sha,
            "branch": checkout.branch,
            "commit_date": commit_date,
            "commit_author": checkout.commit_author,
            "status": snap_status,
            "files_discovered": prep.files_discovered,
            "files_selected": len(prep.files_selected),
            "files_processed": len(to_process),
            "unchanged_files_skipped": unchanged_count,
            "files_skipped": prep.files_skipped,
            "skipped_reasons": prep.skipped_reasons,
            "languages": prep.languages,
            "packages": prep.packages,
            "symbols_extracted": symbols_count,
            "relationships_extracted": rels_count,
            "facts_written": batch_summary["written"],
            "facts_duplicates": batch_summary["duplicates"],
            "facts_expired": facts_expired,
            "parse_errors": len(parse_errors),
            "parse_error_samples": parse_errors[:10],
            "chunks_indexed": len(chunk_embed_rows),
            "nodes_total": int(nodes_total),
            "edges_active": int(active_facts_n),
            "provenance_coverage_pct": provenance_cov,
            "duration_sec": duration_sec,
            "peak_mem_mb": peak_mb,
            "chain_verified": chain_ok,
            "chain_bad_seq": bad_seq,
        }
    except Exception as exc:
        if not was_tracing and tracemalloc.is_tracing():
            tracemalloc.stop()
        raise RuntimeError(redact_secrets(str(exc))) from exc
    finally:
        if checkout and checkout.is_temp:
            _force_rmtree(checkout.repo_dir)
