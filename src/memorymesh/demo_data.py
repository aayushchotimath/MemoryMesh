"""Fictional Atlas demonstration dataset and repeatable seeding."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .config import DEFAULT_PROJECT, DEMO_DIR, db_path
from .db import connect, ensure_project, init_db
from .models import CandidateFact
from .store import record_fact

ATLAS_JSONL = DEMO_DIR / "seed_atlas.jsonl"


def reset_database(path: str | Path | None = None) -> Path:
    target = db_path(path)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(target) + suffix)
        if candidate.exists():
            candidate.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def seed_demo(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    jsonl_path: str | Path | None = None,
) -> dict[str, Any]:
    path = Path(jsonl_path) if jsonl_path else ATLAS_JSONL
    ensure_project(conn, project_id, project_id.title())
    results: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    written_counts: dict[str, int] = {}
    duplicates = 0
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for line in lines:
        try:
            candidate = CandidateFact.model_validate_json(line)
        except ValueError as exc:
            results.append(
                {
                    "outcome": "REJECT",
                    "reason": f"Invalid seed line: {exc}",
                    "statement": line[:120],
                    "duplicate": False,
                }
            )
            counts["REJECT"] = counts.get("REJECT", 0) + 1
            written_counts["REJECT"] = written_counts.get("REJECT", 0) + 1
            continue
        result = record_fact(conn, project_id, candidate)
        counts[result.outcome] = counts.get(result.outcome, 0) + 1
        is_duplicate = bool(result.duplicate or result.outcome == "DUPLICATE")
        if is_duplicate:
            duplicates += 1
        else:
            written_counts[result.outcome] = written_counts.get(result.outcome, 0) + 1
        results.append(
            {
                "outcome": result.outcome,
                "reason": result.reason,
                "fact_id": result.fact_id,
                "conflict_id": result.conflict_id,
                "statement": candidate.display_statement(),
                "duplicate": is_duplicate,
            }
        )
    return {
        "project_id": project_id,
        "seed_file": str(path),
        "lines": len(lines),
        "counts": counts,
        "written_counts": written_counts,
        "duplicates": duplicates,
        "results": results,
    }


def seed_atlas(
    path: str | Path | None = None,
    project_id: str = DEFAULT_PROJECT,
    reset: bool = False,
) -> dict[str, Any]:
    target = reset_database(path) if reset else db_path(path)
    init_db(target, project=project_id)
    conn = connect(target)
    try:
        summary = seed_demo(conn, project_id)
        summary["db_path"] = str(target)
        return summary
    finally:
        conn.close()
