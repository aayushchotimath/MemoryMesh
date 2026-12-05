"""Hybrid retrieval (FTS5 + vector similarity + graph traversal + bitemporal filtering),
impact analysis, and cross-commit repository comparison.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import numpy as np

from .ai import (
    DeterministicAIProvider,
    EmbeddingProvider,
    GeminiAIProvider,
    default_embedding_provider,
)
from .clock import to_date_str
from .config import DEFAULT_PROJECT
from .query import FACT_SQL, STOPWORDS, as_known_facts, as_of_facts, row_to_view, tokenize

FTS_SPECIAL_RE = None
REPO_QUERY_NOISE = STOPWORDS | {
    "where", "when", "why", "what", "defined", "define", "explain", "describe", "happens", "work", "works", "used"
}


def _fts_query(tokens: list[str]) -> str:
    clean = [t.replace('"', "") for t in tokens if len(t) >= 2 and t.replace("_", "").replace("-", "").isalnum()]
    if not clean:
        return ""
    return " OR ".join(f'"{t}"' for t in clean[:10])


def _citation_list(fact: dict[str, Any]) -> list[str]:
    cites: list[str] = []
    for ev in fact.get("evidence") or []:
        uri = ev.get("source_uri") or ""
        loc = ev.get("source_location")
        if uri and loc:
            cites.append(f"{uri}:{loc}")
        elif uri:
            cites.append(uri)
    return cites or list(fact.get("sources") or [])


def ask_repository(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    question: str = "",
    *,
    as_of: str | None = None,
    as_known: str | None = None,
    use_ai: bool = True,
    top_k: int = 8,
    embedding_provider: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    """Hybrid structural + FTS5 + semantic + temporal repository retrieval."""

    q = (question or "").strip()
    if not q:
        return {
            "question": q,
            "answer": "Enter a question about modules, symbols, dependencies, configs, or commit history.",
            "facts": [],
            "chunks": [],
            "used_llm": False,
            "provider": "deterministic",
            "insufficient_evidence": True,
        }

    q_tokens = [t for t in tokenize(q) if t not in REPO_QUERY_NOISE]
    raw_terms = [
        t.lower()
        for t in q.replace("?", " ").replace(",", " ").split()
        if len(t) >= 3 and t.lower() not in REPO_QUERY_NOISE
    ]
    all_terms = list(dict.fromkeys(q_tokens + raw_terms))
    if not all_terms:
        all_terms = tokenize(q)

    # 1. Keyword (FTS5) over indexed code/doc/config chunks
    chunk_scores: dict[str, float] = {}
    chunk_rows_by_id: dict[str, dict[str, Any]] = {}
    fts_expr = _fts_query(all_terms)
    if fts_expr:
        try:
            fts_rows = conn.execute(
                "SELECT c.*, bm25(code_chunks_fts) AS rank_score "
                "FROM code_chunks_fts f JOIN code_chunks c ON c.chunk_id=f.chunk_id "
                "WHERE f.project_id=? AND code_chunks_fts MATCH ? ORDER BY rank_score LIMIT ?",
                (project_id, fts_expr, top_k * 3),
            ).fetchall()
            for idx, r in enumerate(fts_rows):
                d = dict(r)
                chunk_rows_by_id[d["chunk_id"]] = d
                chunk_scores[d["chunk_id"]] = max(0.25, 1.0 - idx * 0.04)
        except sqlite3.OperationalError:
            pass

    # 2. Semantic similarity over chunk_embeddings (numpy dot product)
    emb = embedding_provider or default_embedding_provider(use_api=False)
    q_vec = emb.embed_texts([" ".join(all_terms) or q])[0]
    emb_rows = conn.execute(
        "SELECT e.chunk_id, e.dim, e.vector_blob, c.file_path, c.start_line, c.end_line, "
        "c.symbol_name, c.chunk_kind, c.language, c.text, c.entity_id "
        "FROM chunk_embeddings e JOIN code_chunks c ON c.chunk_id=e.chunk_id "
        "WHERE e.project_id=? AND e.dim=?",
        (project_id, int(emb.dim)),
    ).fetchall()
    if emb_rows:
        mat = np.vstack([np.frombuffer(r["vector_blob"], dtype=np.float32) for r in emb_rows])
        sims = mat @ q_vec
        top_idx = np.argsort(-sims)[: top_k * 2]
        for idx in top_idx:
            sim = float(sims[idx])
            if sim < 0.35:
                continue
            r = emb_rows[int(idx)]
            cid = r["chunk_id"]
            if cid not in chunk_rows_by_id:
                chunk_rows_by_id[cid] = {
                    "chunk_id": cid,
                    "entity_id": r["entity_id"],
                    "file_path": r["file_path"],
                    "start_line": r["start_line"],
                    "end_line": r["end_line"],
                    "symbol_name": r["symbol_name"],
                    "chunk_kind": r["chunk_kind"],
                    "language": r["language"],
                    "text": r["text"],
                }
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + sim * 0.85

    ranked_chunks = sorted(
        (
            {**chunk_rows_by_id[cid], "score": round(score, 3)}
            for cid, score in chunk_scores.items()
        ),
        key=lambda c: c["score"],
        reverse=True,
    )[:top_k]

    # 3. Structural entity + graph traversal + temporal filtering
    matched_entity_ids: set[str] = {
        c["entity_id"] for c in ranked_chunks if c.get("entity_id")
    }
    for term in all_terms[:6]:
        if len(term) < 3:
            continue
        for row in conn.execute(
            "SELECT entity_id FROM entities WHERE project_id=? AND norm_label LIKE ? LIMIT 10",
            (project_id, f"%{term}%"),
        ).fetchall():
            matched_entity_ids.add(row["entity_id"])

    candidate_facts: list[dict[str, Any]] = []
    if as_known:
        candidate_facts = as_known_facts(
            conn, project_id, as_known=as_known, as_of=as_of, include_contested=True
        )
    elif as_of:
        candidate_facts = as_of_facts(
            conn, project_id, as_of=as_of, include_contested=True
        )
    elif matched_entity_ids:
        id_list = list(matched_entity_ids)[:40]
        ph = ",".join("?" for _ in id_list)
        rows = conn.execute(
            FACT_SQL
            + f" WHERE f.project_id=? AND f.status IN ('asserted','confirmed','contested') "
            f"AND (f.subject_id IN ({ph}) OR f.object_entity_id IN ({ph})) LIMIT 160",
            [project_id, *id_list, *id_list],
        ).fetchall()
        candidate_facts = [row_to_view(conn, row) for row in rows]

    # Score candidate facts
    scored_facts: list[dict[str, Any]] = []
    term_set = set(all_terms)
    for fact in candidate_facts:
        text_low = f"{fact['subject_label']} {fact['predicate_label']} {fact['object_label']} {fact['statement']}".lower()
        hits = sum(1 for t in term_set if len(t) >= 3 and t in text_low)
        ent_hit = (
            1.0
            if (fact["subject_id"] in matched_entity_ids or fact.get("object_entity_id") in matched_entity_ids)
            else 0.0
        )
        if hits == 0 and ent_hit == 0.0:
            continue
        lex = min(1.0, hits / max(1, min(len(term_set), 4)))
        conf = float(fact.get("confidence", 0.7))
        auth = float(fact.get("authority", 0.5))
        score = 0.45 * lex + 0.25 * ent_hit + 0.20 * conf + 0.10 * auth
        if score < 0.28:
            continue
        fact["score"] = round(score, 3)
        fact["citations"] = _citation_list(fact)
        scored_facts.append(fact)

    scored_facts.sort(key=lambda f: f["score"], reverse=True)
    top_facts = scored_facts[:top_k]

    insufficient = not top_facts and not ranked_chunks
    provider = GeminiAIProvider() if use_ai else DeterministicAIProvider()
    synth = provider.answer_question(q, top_facts, ranked_chunks)

    return {
        "question": q,
        "answer": synth["answer"],
        "used_llm": bool(synth.get("used_llm")),
        "provider": synth.get("provider", "deterministic"),
        "fallback_reason": synth.get("fallback_reason"),
        "insufficient_evidence": insufficient,
        "facts": top_facts,
        "chunks": ranked_chunks,
    }


def analyze_impact(
    conn: sqlite3.Connection,
    project_id: str,
    target: str,
    max_depth: int = 3,
    limit: int = 60,
) -> dict[str, Any]:
    """Trace direct & transitive dependents, tests, and configs if ``target`` changes."""

    q = (target or "").strip()
    if not q:
        return {"target": q, "seeds": [], "dependents": [], "tests": [], "configs": []}

    seeds = conn.execute(
        "SELECT entity_id, label, entity_type FROM entities "
        "WHERE project_id=? AND status='active' AND (lower(label)=lower(?) OR label LIKE ?) "
        "ORDER BY length(label) ASC LIMIT 10",
        (project_id, q, f"%{q}%"),
    ).fetchall()
    seed_list = [dict(r) for r in seeds]
    if not seed_list:
        return {"target": q, "seeds": [], "dependents": [], "tests": [], "configs": []}

    visited: set[str] = {s["entity_id"] for s in seed_list}
    frontier: set[str] = set(visited)
    dependents: list[dict[str, Any]] = []
    tests: list[dict[str, Any]] = []
    configs: list[dict[str, Any]] = []
    reverse_preds = ("calls", "imports", "inherits", "implements", "depends_on")

    for depth in range(1, max(1, max_depth) + 1):
        if not frontier or len(dependents) >= limit:
            break
        flist = list(frontier)
        ph = ",".join("?" for _ in flist)
        next_frontier: set[str] = set()

        # Incoming edges where target is affected component
        rows = conn.execute(
            FACT_SQL
            + f" WHERE f.project_id=? AND f.status IN ('asserted','confirmed','contested') "
            f"AND f.object_entity_id IN ({ph}) LIMIT 200",
            [project_id, *flist],
        ).fetchall()
        for r in rows:
            view = row_to_view(conn, r)
            pred = view["predicate"]
            cites = _citation_list(view)
            item = {
                "hop": depth,
                "entity_id": view["subject_id"],
                "label": view["subject_label"],
                "entity_type": view["subject_type"],
                "relation": pred,
                "target": view["object_label"],
                "statement": view["statement"],
                "confidence": view["confidence"],
                "citations": cites,
            }
            if pred in reverse_preds:
                dependents.append(item)
                if view["subject_id"] not in visited:
                    visited.add(view["subject_id"])
                    next_frontier.add(view["subject_id"])

        # Outgoing TESTED_BY / CONFIGURED_BY from seed / frontier
        out_rows = conn.execute(
            FACT_SQL
            + f" WHERE f.project_id=? AND f.status IN ('asserted','confirmed','contested') "
            f"AND f.subject_id IN ({ph}) AND f.predicate IN ('tested_by','configured_by') LIMIT 100",
            [project_id, *flist],
        ).fetchall()
        for r in out_rows:
            view = row_to_view(conn, r)
            rec = {
                "hop": depth,
                "label": view["object_label"],
                "entity_type": view["object_type"],
                "relation": view["predicate"],
                "statement": view["statement"],
                "citations": _citation_list(view),
            }
            if view["predicate"] == "tested_by":
                tests.append(rec)
            else:
                configs.append(rec)
        frontier = next_frontier

    return {
        "target": q,
        "seeds": seed_list,
        "dependents": dependents[:limit],
        "tests": tests[:30],
        "configs": configs[:30],
    }


def list_repo_snapshots(conn: sqlite3.Connection, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM repo_snapshots WHERE project_id=? ORDER BY recorded_at DESC",
        (project_id,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["stats"] = json.loads(d.pop("stats_json", "{}") or "{}")
        except json.JSONDecodeError:
            d["stats"] = {}
        try:
            d["limits"] = json.loads(d.pop("limits_json", "{}") or "{}")
        except json.JSONDecodeError:
            d["limits"] = {}
        out.append(d)
    return out


def compare_snapshots(
    conn: sqlite3.Connection,
    project_id: str,
    commit_a: str | None = None,
    commit_b: str | None = None,
    module_filter: str | None = None,
) -> dict[str, Any]:
    """Compare repository beliefs and modified files across two commits/snapshots."""

    snaps = list_repo_snapshots(conn, project_id)
    if not snaps:
        return {"snapshots": [], "added": [], "expired": [], "modified_files": []}

    snap_b = next((s for s in snaps if s["commit_sha"].startswith(commit_b or "")), snaps[0])
    snap_a = None
    if commit_a:
        snap_a = next((s for s in snaps if s["commit_sha"].startswith(commit_a)), None)
    elif len(snaps) > 1:
        snap_a = next((s for s in snaps[1:] if s["commit_sha"] != snap_b["commit_sha"]), snaps[1])

    short_b = snap_b["commit_sha"][:12]
    all_facts_rows = conn.execute(
        FACT_SQL + " WHERE f.project_id=? ORDER BY f.recorded_at DESC LIMIT 600",
        (project_id,),
    ).fetchall()
    mod_filter = (module_filter or "").strip().lower()

    added: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    modified_files: list[str] = []

    for r in all_facts_rows:
        view = row_to_view(conn, r)
        hay = f"{view['subject_label']} {view['object_label']} {' '.join(view['sources'])}".lower()
        if mod_filter and mod_filter not in hay:
            continue
        view["citations"] = _citation_list(view)
        if view["predicate"] == "modified_by" and short_b in (view["object_label"] or ""):
            if view["subject_label"] not in modified_files:
                modified_files.append(view["subject_label"])
        if view["status"] == "expired" or (view["superseded_at"] and snap_a and view["recorded_at"] < snap_b["recorded_at"]):
            expired.append(view)
        elif view["recorded_at"] >= snap_b["recorded_at"]:
            added.append(view)

    return {
        "snapshot_a": snap_a,
        "snapshot_b": snap_b,
        "module_filter": module_filter,
        "modified_files": sorted(modified_files)[:100],
        "added": added[:60],
        "expired": expired[:60],
    }
