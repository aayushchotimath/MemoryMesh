-- MemoryMesh v2 repository intelligence schema (SQLite 3.35+ with FTS5).

CREATE TABLE IF NOT EXISTS repositories (
    repo_id         TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(project_id),
    source_kind     TEXT NOT NULL CHECK (source_kind IN ('github', 'local')),
    source_url      TEXT,
    local_path      TEXT,
    default_branch  TEXT,
    active_branch   TEXT,
    head_commit     TEXT,
    metadata_json   TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_repositories_project
    ON repositories(project_id);

CREATE TABLE IF NOT EXISTS repo_snapshots (
    snapshot_id             TEXT PRIMARY KEY,
    repo_id                 TEXT NOT NULL REFERENCES repositories(repo_id),
    project_id              TEXT NOT NULL REFERENCES projects(project_id),
    commit_sha              TEXT NOT NULL,
    branch                  TEXT,
    commit_author           TEXT,
    commit_date             TEXT,
    commit_message          TEXT,
    status                  TEXT NOT NULL CHECK (status IN ('running', 'completed', 'partial', 'failed')),
    files_discovered        INTEGER NOT NULL DEFAULT 0,
    files_processed         INTEGER NOT NULL DEFAULT 0,
    files_skipped           INTEGER NOT NULL DEFAULT 0,
    parse_errors            INTEGER NOT NULL DEFAULT 0,
    symbols_extracted       INTEGER NOT NULL DEFAULT 0,
    relationships_extracted INTEGER NOT NULL DEFAULT 0,
    duration_sec            REAL NOT NULL DEFAULT 0.0,
    peak_mem_mb             REAL NOT NULL DEFAULT 0.0,
    limits_json             TEXT NOT NULL DEFAULT '{}',
    stats_json              TEXT NOT NULL DEFAULT '{}',
    recorded_at             TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_repo_snapshots_project
    ON repo_snapshots(project_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_repo_snapshots_commit
    ON repo_snapshots(project_id, commit_sha);

CREATE TABLE IF NOT EXISTS repo_file_cache (
    project_id      TEXT NOT NULL REFERENCES projects(project_id),
    file_path       TEXT NOT NULL,
    content_hash    TEXT NOT NULL,
    commit_sha      TEXT,
    language        TEXT,
    file_kind       TEXT,
    size_bytes      INTEGER NOT NULL DEFAULT 0,
    symbol_count    INTEGER NOT NULL DEFAULT 0,
    fact_ids_json   TEXT NOT NULL DEFAULT '[]',
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted')),
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (project_id, file_path)
);

CREATE INDEX IF NOT EXISTS idx_repo_file_cache_status
    ON repo_file_cache(project_id, status);

CREATE TABLE IF NOT EXISTS code_chunks (
    chunk_id        TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(project_id),
    entity_id       TEXT,
    file_path       TEXT NOT NULL,
    start_line      INTEGER NOT NULL DEFAULT 1,
    end_line        INTEGER NOT NULL DEFAULT 1,
    symbol_name     TEXT,
    chunk_kind      TEXT NOT NULL DEFAULT 'code' CHECK (chunk_kind IN ('code', 'doc', 'config')),
    language        TEXT,
    content_hash    TEXT NOT NULL,
    commit_sha      TEXT,
    text            TEXT NOT NULL,
    recorded_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_code_chunks_file
    ON code_chunks(project_id, file_path);
CREATE INDEX IF NOT EXISTS idx_code_chunks_entity
    ON code_chunks(project_id, entity_id);

CREATE VIRTUAL TABLE IF NOT EXISTS code_chunks_fts USING fts5(
    chunk_id UNINDEXED,
    project_id UNINDEXED,
    file_path,
    symbol_name,
    text,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS chunk_embeddings (
    chunk_id        TEXT PRIMARY KEY REFERENCES code_chunks(chunk_id) ON DELETE CASCADE,
    project_id      TEXT NOT NULL,
    provider        TEXT NOT NULL,
    dim             INTEGER NOT NULL,
    vector_blob     BLOB NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_project
    ON chunk_embeddings(project_id);
