"""SQLite connection, migration, and bootstrap helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .clock import utcnow_iso
from .config import (
    DEFAULT_PROJECT,
    DEFAULT_PROJECT_NAME,
    PROJECT_ROOT,
    db_path,
)
from .policy import all_predicates, load_policies

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
SCHEMA_VERSION = 2


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    target = db_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.DatabaseError:
        pass
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def ensure_project(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    name: str | None = None,
    root_path: str | None = None,
) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO projects(project_id, name, root_path, created_at) "
        "VALUES (?, ?, ?, ?)",
        (project_id, name or project_id.title(), str(root_path or PROJECT_ROOT), utcnow_iso()),
    )
    conn.execute(
        "INSERT OR IGNORE INTO projections_meta(project_id, last_event_seq, schema_version, updated_at) "
        "VALUES (?, 0, ?, ?)",
        (project_id, SCHEMA_VERSION, utcnow_iso()),
    )


def sync_predicates(conn: sqlite3.Connection) -> None:
    now = utcnow_iso()
    policies = load_policies()
    for name, config in all_predicates(policies).items():
        conn.execute(
            "INSERT OR IGNORE INTO predicates"
            "(predicate, description, cardinality, conflict_mode, object_type, default_arbitration, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                config.get("description") or "",
                config.get("cardinality", "many"),
                config.get("conflict_mode", "multi"),
                "entity",
                config.get("arbitration", "manual"),
                now,
            ),
        )


def _apply_migrations(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    for sql_path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = int(sql_path.stem.split("_", 1)[0])
        if conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=?", (version,)
        ).fetchone():
            continue
        sql = sql_path.read_text(encoding="utf-8")
        conn.executescript(sql)
        conn.execute(
            "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
            (version, utcnow_iso()),
        )
    conn.commit()


def init_db(path: str | Path | None = None, project: str = DEFAULT_PROJECT) -> Path:
    target = db_path(path)
    conn = connect(target)
    try:
        _apply_migrations(conn)
        ensure_project(conn, DEFAULT_PROJECT, DEFAULT_PROJECT_NAME)
        if project != DEFAULT_PROJECT:
            ensure_project(conn, project, project.title())
        sync_predicates(conn)
        conn.commit()
    finally:
        conn.close()
    return target


def schema_versions(conn: sqlite3.Connection) -> list[int]:
    if not _table_exists(conn, "schema_migrations"):
        return []
    return [int(row["version"]) for row in conn.execute("SELECT version FROM schema_migrations")]
