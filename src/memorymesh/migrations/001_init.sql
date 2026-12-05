-- MemoryMesh initial schema (SQLite 3.35+).
-- Valid time is day-level ISO date text. Transaction time is UTC ISO-8601 text.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    project_id  TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    root_path   TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entities (
    entity_id    TEXT PRIMARY KEY,
    project_id   TEXT NOT NULL REFERENCES projects(project_id),
    entity_type  TEXT NOT NULL,
    label        TEXT NOT NULL,
    norm_label   TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active', 'merged', 'retired')),
    merged_into  TEXT REFERENCES entities(entity_id),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    attributes_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (project_id, entity_type, norm_label)
);

CREATE INDEX IF NOT EXISTS idx_entities_label
    ON entities(project_id, norm_label);
CREATE INDEX IF NOT EXISTS idx_entities_type
    ON entities(project_id, entity_type, status);

CREATE TABLE IF NOT EXISTS entity_aliases (
    alias_id     TEXT PRIMARY KEY,
    project_id   TEXT NOT NULL,
    entity_id    TEXT NOT NULL REFERENCES entities(entity_id),
    alias        TEXT NOT NULL,
    norm_alias   TEXT NOT NULL,
    source       TEXT,
    created_at   TEXT NOT NULL,
    UNIQUE (project_id, norm_alias)
);

CREATE INDEX IF NOT EXISTS idx_aliases_entity
    ON entity_aliases(entity_id);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id   TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL,
    source_kind   TEXT NOT NULL
                  CHECK (source_kind IN (
                    'code', 'doc', 'paper', 'commit', 'pull_request',
                    'issue', 'conversation', 'human', 'inference',
                    'import', 'other')),
    source_uri    TEXT NOT NULL,
    source_location TEXT,
    content_hash  TEXT NOT NULL,
    excerpt       TEXT,
    captured_at   TEXT NOT NULL,
    actor         TEXT,
    extractor     TEXT,
    trust_level   TEXT NOT NULL DEFAULT 'untrusted'
                  CHECK (trust_level IN ('untrusted', 'reviewed', 'trusted')),
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_evidence_hash
    ON evidence(content_hash);
CREATE INDEX IF NOT EXISTS idx_evidence_source
    ON evidence(project_id, source_kind, source_uri);

CREATE TABLE IF NOT EXISTS predicates (
    predicate        TEXT PRIMARY KEY,
    description      TEXT,
    cardinality      TEXT NOT NULL CHECK (cardinality IN ('one', 'many')),
    conflict_mode    TEXT NOT NULL
                     CHECK (conflict_mode IN ('exclusive', 'multi', 'cumulative', 'none')),
    object_type      TEXT,
    default_arbitration TEXT NOT NULL DEFAULT 'manual'
                     CHECK (default_arbitration IN (
                       'manual', 'authority', 'authority_then_recency',
                       'corroboration', 'recency', 'confidence',
                       'specificity', 'policy')),
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS facts (
    fact_id            TEXT PRIMARY KEY,
    lineage_id         TEXT NOT NULL,
    project_id         TEXT NOT NULL REFERENCES projects(project_id),

    subject_id         TEXT NOT NULL REFERENCES entities(entity_id),
    predicate          TEXT NOT NULL,
    scope_key          TEXT NOT NULL DEFAULT '',
    polarity           INTEGER NOT NULL DEFAULT 1
                       CHECK (polarity IN (-1, 1)),

    object_kind        TEXT NOT NULL
                       CHECK (object_kind IN ('entity', 'literal', 'json')),
    object_entity_id   TEXT REFERENCES entities(entity_id),
    object_literal     TEXT,
    object_type        TEXT,
    object_json        TEXT,

    statement          TEXT NOT NULL,
    confidence         REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    source_authority   REAL NOT NULL DEFAULT 0.5
                       CHECK (source_authority >= 0.0 AND source_authority <= 1.0),

    status             TEXT NOT NULL
                       CHECK (status IN (
                         'asserted', 'confirmed', 'contested',
                         'superseded', 'retracted', 'expired')),

    valid_from         TEXT NOT NULL,
    valid_to           TEXT,
    valid_precision    TEXT NOT NULL DEFAULT 'day'
                       CHECK (valid_precision IN ('day', 'second', 'unknown')),

    recorded_at        TEXT NOT NULL,
    superseded_at      TEXT,

    supersedes_fact_id    TEXT REFERENCES facts(fact_id),
    superseded_by_fact_id TEXT REFERENCES facts(fact_id),
    version               INTEGER NOT NULL DEFAULT 1,

    conflict_id        TEXT,
    evidence_status    TEXT NOT NULL DEFAULT 'unverified'
                       CHECK (evidence_status IN ('unverified', 'supported', 'disputed')),

    attributes_json    TEXT NOT NULL DEFAULT '{}',

    CHECK (valid_to IS NULL OR valid_to > valid_from),
    CHECK (
      (object_kind = 'entity'  AND object_entity_id IS NOT NULL) OR
      (object_kind = 'literal' AND object_literal IS NOT NULL) OR
      (object_kind = 'json'    AND object_json IS NOT NULL)
    ),
    CHECK (status NOT IN ('superseded', 'retracted') OR superseded_at IS NOT NULL),
    CHECK (superseded_by_fact_id IS NULL OR superseded_by_fact_id <> fact_id)
);

CREATE INDEX IF NOT EXISTS idx_facts_subject_pred
    ON facts(project_id, subject_id, predicate, scope_key, status);
CREATE INDEX IF NOT EXISTS idx_facts_valid
    ON facts(project_id, valid_from, valid_to);
CREATE INDEX IF NOT EXISTS idx_facts_recorded
    ON facts(project_id, recorded_at, superseded_at);
CREATE INDEX IF NOT EXISTS idx_facts_lineage
    ON facts(lineage_id, version);
CREATE INDEX IF NOT EXISTS idx_facts_conflict
    ON facts(conflict_id);

CREATE TABLE IF NOT EXISTS fact_evidence (
    fact_id      TEXT NOT NULL REFERENCES facts(fact_id),
    evidence_id  TEXT NOT NULL REFERENCES evidence(evidence_id),
    role         TEXT NOT NULL DEFAULT 'supports'
                 CHECK (role IN ('supports', 'contradicts', 'context')),
    weight       REAL NOT NULL DEFAULT 1.0 CHECK (weight >= 0.0),
    PRIMARY KEY (fact_id, evidence_id, role)
);

CREATE INDEX IF NOT EXISTS idx_fact_evidence_evidence
    ON fact_evidence(evidence_id);

CREATE TABLE IF NOT EXISTS ingest_keys (
    key        TEXT PRIMARY KEY,
    fact_id    TEXT NOT NULL REFERENCES facts(fact_id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id          TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL,
    subject_id           TEXT NOT NULL REFERENCES entities(entity_id),
    predicate            TEXT NOT NULL,
    scope_key            TEXT NOT NULL DEFAULT '',
    severity             TEXT NOT NULL
                         CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    status               TEXT NOT NULL
                         CHECK (status IN ('open', 'resolved', 'dismissed')),
    opened_at            TEXT NOT NULL,
    resolved_at          TEXT,
    resolution_method    TEXT
                         CHECK (resolution_method IN (
                           'authority', 'corroboration', 'recency', 'confidence',
                           'specificity', 'policy', 'llm', 'human', 'none')),
    resolution_rationale TEXT,
    winner_fact_id       TEXT REFERENCES facts(fact_id),
    attributes_json      TEXT NOT NULL DEFAULT '{}',
    CHECK (status <> 'resolved' OR winner_fact_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_conflicts_open
    ON conflicts(project_id, status, severity, opened_at);

CREATE TABLE IF NOT EXISTS conflict_members (
    conflict_id TEXT NOT NULL REFERENCES conflicts(conflict_id),
    fact_id     TEXT NOT NULL REFERENCES facts(fact_id),
    position    TEXT NOT NULL DEFAULT 'contender'
                CHECK (position IN ('contender', 'winner', 'loser')),
    score       REAL,
    PRIMARY KEY (conflict_id, fact_id)
);

CREATE TABLE IF NOT EXISTS fact_status_history (
    fact_id       TEXT NOT NULL REFERENCES facts(fact_id),
    status        TEXT NOT NULL,
    effective_at  TEXT NOT NULL,
    event_id      TEXT NOT NULL,
    PRIMARY KEY (fact_id, effective_at, event_id)
);

CREATE INDEX IF NOT EXISTS idx_status_history
    ON fact_status_history(fact_id, effective_at);

CREATE TABLE IF NOT EXISTS events (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        TEXT NOT NULL UNIQUE,
    project_id      TEXT NOT NULL,
    event_type      TEXT NOT NULL,
    aggregate_type  TEXT NOT NULL,
    aggregate_id    TEXT NOT NULL,
    actor           TEXT NOT NULL,
    recorded_at     TEXT NOT NULL,
    payload_json    TEXT NOT NULL,
    prev_hash       TEXT NOT NULL,
    hash            TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_aggregate
    ON events(aggregate_type, aggregate_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_type
    ON events(project_id, event_type, seq);

CREATE TABLE IF NOT EXISTS projections_meta (
    project_id      TEXT PRIMARY KEY,
    last_event_seq  INTEGER NOT NULL DEFAULT 0,
    schema_version  INTEGER NOT NULL,
    updated_at      TEXT NOT NULL
);

-- Presentation projection: one row per ingestion attempt, including rejects.
CREATE TABLE IF NOT EXISTS ingest_results (
    result_id      TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL,
    recorded_at    TEXT NOT NULL,
    outcome        TEXT NOT NULL
                   CHECK (outcome IN ('ADD', 'SUPERSEDE', 'COEXIST', 'CONFLICT', 'REJECT')),
    reason         TEXT NOT NULL,
    subject_label  TEXT,
    predicate      TEXT,
    object_text    TEXT,
    scope_key      TEXT,
    fact_id        TEXT,
    conflict_id    TEXT,
    candidate_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ingest_results_time
    ON ingest_results(project_id, recorded_at DESC);
