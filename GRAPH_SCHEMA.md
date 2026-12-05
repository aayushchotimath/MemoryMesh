# Graph Schema

> [!NOTE]
> **Implementation Status (v2):** The live DDL in `src/memorymesh/migrations/001_init.sql` matches Part B closely with minor v2 adaptations: `ingest_results` table was added to surface every persisted ingestion attempt (including `REJECT`), `fact_status_history` uses `PRIMARY KEY (fact_id, effective_at, event_id)`, and `fact_fts` was omitted in favor of `query.py`'s tokenized scoring. `EvidenceIn.source_date` is stored in `evidence.metadata_json` when explicitly provided (never fabricated). `graph.py` and `export.py` preserve Graphify `graph.json` v1 compatibility while adding node-level and edge-level provenance & history attributes.

This document specifies two things:

1. **Part A — Graphify's actual graph schema** (`graph.json`, schema version 1), verified from source.
2. **Part B — MemoryMesh's proposed schema**: a bitemporal fact ledger plus a graph projection that remains compatible with Graphify's node-link format.

Part A is descriptive and must not be changed. Part B is the design MemoryMesh will implement.

---

# Part A — Graphify `graph.json` schema (v1)

## A1. Top-level envelope

Graphify uses NetworkX node-link JSON (`json_graph.node_link_data(G, edges="links")`).

```json
{
  "directed": false,
  "multigraph": false,
  "graph": {
    "schema_version": 1,
    "graphify_version": "0.9.126",
    "hyperedges": []
  },
  "nodes": [],
  "links": [],
  "hyperedges": [],
  "built_at_commit": "32836e2b92d7e5e65f709f6d920e4c13af5e59f6"
}
```

| Field | Type | Notes |
|---|---|---|
| `directed` | boolean | Graphify builds an undirected `nx.Graph` by default; true edge direction is preserved in `_src`/`_tgt` |
| `multigraph` | boolean | Set true when parallel links survive export |
| `graph` | object | Metadata container |
| `graph.schema_version` | integer | `GRAPH_SCHEMA_VERSION = 1` (`graphify/export.py:202`) |
| `graph.graphify_version` | string | Installed package version, if resolvable |
| `graph.hyperedges` | array | Mirrors top-level hyperedges |
| `nodes` | array | Node objects |
| `links` | array | Edge objects (NetworkX ≤3.1 compatibility may use `edges`) |
| `hyperedges` | array | Group relationships (3+ nodes) |
| `built_at_commit` | string | Optional git HEAD of the repo the graph describes |

**Serialization invariants** (`export.py:386-639`):

- Atomic replace; no partial writes.
- Canonical key order: identity keys first (`id`, `label`; `source`, `target`, `relation`), then sorted keys.
- Non-finite floats sanitized to `null`.
- Refuses to overwrite an existing graph with a smaller one unless forced (shrink guard).
- `_src`/`_tgt` popped and used to restore true direction.
- `confidence_score` backfilled if missing.
- Dangling edges pruned by `prune_dangling_edges`.

## A2. Node schema

```json
{
  "id": "orbit_api_db",
  "label": "orbit_api_db",
  "file_type": "code",
  "source_file": "services/orbit-api/db.py",
  "source_location": "L12-L40",
  "community": 3,
  "community_name": "Orbit API",
  "norm_label": "orbit_api_db"
}
```

| Field | Required | Type | Enum / notes |
|---|---|---|---|
| `id` | yes | string | Canonical normalized ID |
| `label` | yes | string | Human-readable label |
| `file_type` | yes | string | `code`, `document`, `paper`, `image`, `rationale`, `concept` |
| `source_file` | yes | string | Repo-relative path |
| `source_location` | no | string | Line/range or heading |
| `community` | no | integer | Assigned at export |
| `community_name` | no | string | Human label, if curated |
| `norm_label` | no | string | Diacritic-stripped lowercase label, added at export |
| extra attributes | no | any | Extractor-supplied; not a closed schema |

**Validation** (`validate.py:4-6`):

```python
VALID_FILE_TYPES = {"code", "document", "paper", "image", "rationale", "concept"}
REQUIRED_NODE_FIELDS = {"id", "label", "file_type", "source_file"}
```

## A3. Edge schema

```json
{
  "source": "orbit_api",
  "target": "orbit_api_db",
  "relation": "imports",
  "confidence": "EXTRACTED",
  "confidence_score": 1.0,
  "source_file": "services/orbit-api/app.py",
  "source_location": "L4",
  "weight": 1.0,
  "also_seen": [
    {
      "confidence": "INFERRED",
      "confidence_score": 0.75,
      "source_file": "services/orbit-api/worker.py",
      "source_location": "L9"
    }
  ],
  "_src": "orbit_api",
  "_tgt": "orbit_api_db"
}
```

| Field | Required | Type | Notes |
|---|---|---|---|
| `source` | yes | string | Node ID |
| `target` | yes | string | Node ID |
| `relation` | yes | string | Verb phrase |
| `confidence` | yes | enum | `EXTRACTED`, `INFERRED`, `AMBIGUOUS` |
| `confidence_score` | conditional | float | 0.0–1.0; required for `INFERRED` per spec; backfilled on export |
| `source_file` | yes | string | Where the relationship was found |
| `source_location` | no | string | Line/range |
| `weight` | no | float | Finite, non-negative; default `1.0` |
| `also_seen` | no | array | Repeated evidence, weakest first |
| `context` | no | string | Optional extraction context |
| `_src`, `_tgt` | no | string | True direction through undirected storage |

**Confidence defaults when missing** (`export.py:223`):

| Tier | Default score |
|---|---|
| `EXTRACTED` | 1.0 |
| `INFERRED` | 0.55 |
| `AMBIGUOUS` | 0.2 |

**INFERRED rubric** (`docs/how-it-works.md:44-49`): 0.95 near-certain, 0.85 strong, 0.75 reasonable, 0.65 weak, 0.55 speculative. `0.5` is explicitly forbidden as a default.

**`also_seen` semantics** (`docs/how-it-works.md:100`, `build.py:267-337`): when the same relation between the same two nodes is found multiple times, the edge keeps the highest-confidence copy and lists every other copy's `confidence`, `confidence_score`, `source_file`, and `source_location`, sorted weakest first. This is Graphify's lightweight provenance mechanism.

**Observed relation values** include: `contains`, `calls`, `rationale_for`, `inherits`, `uses`, `method`, `imports`, `imports_from`, `semantically_similar_to`, `implements`, `references`, `re_exports`.

## A4. Hyperedge schema

Hyperedges are stored in `G.graph["hyperedges"]` and serialized at the top level (`export.py:226-240`, `614-618`). They are not in `links`.

```json
{
  "id": "he_001",
  "members": ["orbit_api", "orbit_worker", "orbit_scheduler"],
  "relation": "same_deployment",
  "source_file": "docs/architecture.md",
  "confidence": "INFERRED",
  "confidence_score": 0.75
}
```

Graphify skips id-less persisted entries when seeding its dedup set and persists incoming entries verbatim; consumers should tolerate missing optional fields.

## A5. Node ID conventions

- Lowercase, normalized, `_`-separated.
- File nodes: path-derived stem (all path segments preserved, separators collapsed).
- Symbol nodes: `<file_stem>_<symbol>` or language-specific forms.
- Normalization recipe (`ids.py`): `casefold → NFKC` to fixpoint, `[^\w]+ → _`, collapse `_`, strip `_`.
- Collisions salted with a stable 12-hex SHA-1 (`decl_salt`).
- IDs are **not** guaranteed stable across major extractor changes; treat `id` as a cache key, not a permanent external identifier.

## A6. Compatibility notes

- Accept `links` or `edges` on read (`validate.py:62-63`).
- `directed` may be false while `_src`/`_tgt` carry direction.
- `multigraph` may be true; parallel edges can share endpoints and relation.
- `community` may be absent on hand-built or reloaded graphs.
- Extra node/edge attributes must be preserved, not rejected.

---

# Part B — MemoryMesh temporal schema (proposed)

## B1. Design decisions

1. **Event-sourced system of record.** An append-only `events` table is the truth. `entities`, `facts`, `evidence`, and `conflicts` are projections that can be rebuilt.
2. **Bitemporal facts.** Every fact has *valid time* (`valid_from`, `valid_to`) and *transaction time* (`recorded_at`, `superseded_at`).
3. **No destructive deletes.** Retraction, supersession, and expiry are lifecycle transitions recorded as events.
4. **Evidence-first.** Facts link to one or more immutable evidence records.
5. **Predicate registry.** Cardinality and conflict behavior are declared, not guessed.
6. **Graphify-compatible projection.** The exported graph keeps `nodes`/`links`/`hyperedges` so existing viewers and Graphify tools can consume it.

## B2. Conceptual model

```
Project 1 ──── * Entity ──── * EntityAlias
                   │
                   │ subject
                   ▼
                 Fact ──── * FactEvidence ──── 1 Evidence
                   │
                   ├── lineage_id (version chain)
                   ├── supersedes_fact_id
                   ├── superseded_by_fact_id
                   └── conflict membership
                          │
                          ▼
                      Conflict ──── * ConflictMember
                          │
                          └── winner_fact_id

Event (append-only, hash-chained) ── references any aggregate
```

## B3. SQLite DDL

> Target: SQLite 3.35+ with FTS5. Use `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`.
> All timestamps are UTC ISO-8601 text: `YYYY-MM-DDTHH:MM:SS.ffffffZ`.
> Date-only values are allowed for `valid_from`/`valid_to` with `valid_precision='day'`.

```sql
-- ─────────────────────────────────────────────────────────────
-- Database metadata
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    project_id  TEXT PRIMARY KEY,          -- ULID or stable slug
    name        TEXT NOT NULL,
    root_path   TEXT,
    created_at  TEXT NOT NULL
);

-- ─────────────────────────────────────────────────────────────
-- Entities (projection)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS entities (
    entity_id    TEXT PRIMARY KEY,         -- ent_<ulid> or deterministic
    project_id   TEXT NOT NULL REFERENCES projects(project_id),
    entity_type  TEXT NOT NULL,            -- service, repo, file, symbol, decision,
                                           -- person, team, technology, concept, ...
    label        TEXT NOT NULL,
    norm_label   TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active', 'merged', 'retired')),
    merged_into  TEXT REFERENCES entities(entity_id),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    attributes_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (project_id, entity_type, norm_label),
    CHECK (status <> 'merged' OR merged_into IS NOT NULL)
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
    source       TEXT,                     -- extractor, human, graphify, ...
    created_at   TEXT NOT NULL,
    UNIQUE (project_id, norm_alias)
);

CREATE INDEX IF NOT EXISTS idx_aliases_entity
    ON entity_aliases(entity_id);

-- ─────────────────────────────────────────────────────────────
-- Evidence (immutable records)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS evidence (
    evidence_id   TEXT PRIMARY KEY,        -- ev_<ulid>
    project_id    TEXT NOT NULL,
    source_kind   TEXT NOT NULL
                  CHECK (source_kind IN (
                    'code', 'doc', 'paper', 'commit', 'pull_request',
                    'issue', 'conversation', 'human', 'inference',
                    'import', 'other')),
    source_uri    TEXT NOT NULL,           -- path, URL, commit, MCP actor, ...
    source_location TEXT,                  -- line range, heading, commit hunk
    content_hash  TEXT NOT NULL,           -- sha256 of normalized content
    excerpt       TEXT,                    -- redacted, length-capped
    captured_at   TEXT NOT NULL,
    actor         TEXT,                    -- person/agent/system
    extractor     TEXT,                    -- adapter name + version
    trust_level   TEXT NOT NULL DEFAULT 'untrusted'
                  CHECK (trust_level IN ('untrusted', 'reviewed', 'trusted')),
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_evidence_hash
    ON evidence(content_hash);
CREATE INDEX IF NOT EXISTS idx_evidence_source
    ON evidence(project_id, source_kind, source_uri);

-- ─────────────────────────────────────────────────────────────
-- Predicate registry
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS predicates (
    predicate        TEXT PRIMARY KEY,
    description      TEXT,
    cardinality      TEXT NOT NULL CHECK (cardinality IN ('one', 'many')),
    conflict_mode    TEXT NOT NULL
                     CHECK (conflict_mode IN ('exclusive', 'multi', 'cumulative', 'none')),
    object_type      TEXT,                 -- entity | string | number | boolean | date | json
    default_arbitration TEXT NOT NULL DEFAULT 'manual'
                     CHECK (default_arbitration IN (
                       'manual', 'authority', 'authority_then_recency',
                       'corroboration', 'recency', 'confidence',
                       'specificity', 'policy')),
    created_at       TEXT NOT NULL
);

-- ─────────────────────────────────────────────────────────────
-- Facts (bitemporal projection; one row per assertion version)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS facts (
    fact_id            TEXT PRIMARY KEY,   -- fact_<ulid>
    lineage_id         TEXT NOT NULL,      -- stable id for the claim chain
    project_id         TEXT NOT NULL REFERENCES projects(project_id),

    subject_id         TEXT NOT NULL REFERENCES entities(entity_id),
    predicate          TEXT NOT NULL,
    scope_key          TEXT NOT NULL DEFAULT '',  -- e.g. repo|env|region
    polarity           INTEGER NOT NULL DEFAULT 1
                       CHECK (polarity IN (-1, 1)),

    object_kind        TEXT NOT NULL
                       CHECK (object_kind IN ('entity', 'literal', 'json')),
    object_entity_id   TEXT REFERENCES entities(entity_id),
    object_literal     TEXT,
    object_type        TEXT,               -- string, number, boolean, date, datetime, json
    object_json        TEXT,

    statement          TEXT NOT NULL,      -- normalized human-readable claim
    confidence         REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    source_authority   REAL NOT NULL DEFAULT 0.5
                       CHECK (source_authority >= 0.0 AND source_authority <= 1.0),

    status             TEXT NOT NULL
                       CHECK (status IN (
                         'asserted', 'confirmed', 'contested',
                         'superseded', 'retracted', 'expired')),

    -- Valid time (world)
    valid_from         TEXT NOT NULL,
    valid_to           TEXT,
    valid_precision    TEXT NOT NULL DEFAULT 'day'
                       CHECK (valid_precision IN ('day', 'second', 'unknown')),

    -- Transaction time (belief)
    recorded_at        TEXT NOT NULL,
    superseded_at      TEXT,

    -- Lineage
    supersedes_fact_id    TEXT REFERENCES facts(fact_id),
    superseded_by_fact_id TEXT REFERENCES facts(fact_id),
    version               INTEGER NOT NULL DEFAULT 1,

    -- Conflict + evidence state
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

-- Idempotency keys for re-ingestion
CREATE TABLE IF NOT EXISTS ingest_keys (
    key        TEXT PRIMARY KEY,           -- sha256 of canonical candidate + evidence hash
    fact_id    TEXT NOT NULL REFERENCES facts(fact_id),
    created_at TEXT NOT NULL
);

-- ─────────────────────────────────────────────────────────────
-- Conflicts
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id          TEXT PRIMARY KEY, -- cfl_<ulid>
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

-- ─────────────────────────────────────────────────────────────
-- Status history (for as-known reconstruction)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fact_status_history (
    fact_id       TEXT NOT NULL REFERENCES facts(fact_id),
    status        TEXT NOT NULL,
    effective_at  TEXT NOT NULL,
    event_id      TEXT NOT NULL,
    PRIMARY KEY (fact_id, effective_at)
);

CREATE INDEX IF NOT EXISTS idx_status_history
    ON fact_status_history(fact_id, effective_at);

-- ─────────────────────────────────────────────────────────────
-- Event log (append-only; system of record)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS events (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        TEXT NOT NULL UNIQUE,  -- evt_<ulid>
    project_id      TEXT NOT NULL,
    event_type      TEXT NOT NULL,         -- see B6
    aggregate_type  TEXT NOT NULL,         -- fact | entity | conflict | evidence | project
    aggregate_id    TEXT NOT NULL,
    actor           TEXT NOT NULL,         -- human:<id>, agent:<id>, system:<component>
    recorded_at     TEXT NOT NULL,
    payload_json    TEXT NOT NULL,
    prev_hash       TEXT NOT NULL,
    hash            TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_aggregate
    ON events(aggregate_type, aggregate_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_type
    ON events(project_id, event_type, seq);

-- ─────────────────────────────────────────────────────────────
-- Projection metadata + full-text search
-- ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS projections_meta (
    project_id      TEXT PRIMARY KEY,
    last_event_seq  INTEGER NOT NULL DEFAULT 0,
    schema_version  INTEGER NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS fact_fts USING fts5(
    fact_id UNINDEXED,
    statement,
    subject_label,
    predicate,
    object_text,
    evidence_text,
    tokenize = 'unicode61 remove_diacritics 2'
);
```

### B3.1 Why these choices

| Choice | Rationale |
|---|---|
| Text timestamps | Lexicographic ordering matches chronological ordering when UTC ISO-8601 is used; portable and human-readable |
| `lineage_id` + `version` | A claim can be corrected without losing the chain; `fact_id` remains stable per assertion |
| `scope_key` | Prevents false conflicts across environments/repos/regions |
| `object_kind` | Supports entity references and literal values in one table |
| `fact_evidence` join | Many-to-many evidence; roles distinguish support from contradiction |
| `fact_status_history` | Enables "status as known at K" without replaying the entire log |
| `events` hash chain | Tamper-evident audit trail; cheap to compute |
| `ingest_keys` | Idempotent re-ingestion without deduplicating by fuzzy text |
| FTS5 | Free, fast lexical retrieval; no external search service |

## B4. Status semantics

| Status | Meaning | Terminal? | Can transition to |
|---|---|---|---|
| `asserted` | Recorded but not yet corroborated | No | `confirmed`, `contested`, `superseded`, `retracted`, `expired` |
| `confirmed` | Corroborated by independent evidence or authority | No | `contested`, `superseded`, `retracted`, `expired` |
| `contested` | Conflicts with another active fact; unresolved | No | `asserted`, `confirmed`, `superseded`, `retracted` |
| `superseded` | Replaced by a newer fact; historical value remains | Yes | — |
| `retracted` | No longer believed; was wrong or withdrawn | Yes | — |
| `expired` | Valid interval ended without a replacement | Yes | — |

**Important:** `contested` is an *epistemic* state, not a truth value. A contested fact is still stored and returned when `include_contested=true`.

## B5. Temporal semantics

### B5.1 Two timelines

| Timeline | Fields | Question answered |
|---|---|---|
| Valid time | `valid_from`, `valid_to` | "When was this true in the world?" |
| Transaction time | `recorded_at`, `superseded_at` | "When did MemoryMesh believe this?" |

### B5.2 Current belief

```sql
-- Facts believed now and valid now
SELECT *
FROM facts
WHERE project_id = :project
  AND status IN ('asserted', 'confirmed', 'contested')
  AND valid_from <= :now
  AND (valid_to IS NULL OR valid_to > :now)
  AND recorded_at <= :now
  AND (superseded_at IS NULL OR superseded_at > :now);
```

### B5.3 As-of valid time (current belief)

```sql
SELECT *
FROM facts
WHERE project_id = :project
  AND status IN ('asserted', 'confirmed', 'contested')
  AND valid_from <= :t
  AND (valid_to IS NULL OR valid_to > :t)
  AND recorded_at <= :now
  AND (superseded_at IS NULL OR superseded_at > :now);
```

### B5.4 As-known at transaction time `K`

```sql
SELECT f.*,
       (SELECT h.status
          FROM fact_status_history h
         WHERE h.fact_id = f.fact_id
           AND h.effective_at <= :K
         ORDER BY h.effective_at DESC
         LIMIT 1) AS status_as_of
FROM facts f
WHERE f.project_id = :project
  AND f.recorded_at <= :K
  AND (f.superseded_at IS NULL OR f.superseded_at > :K);
```

This is the query that answers: *"What did we believe on date K, even if we later learned otherwise?"*

### B5.5 Supersession

When fact `B` supersedes fact `A`:

1. Insert `B` with `supersedes_fact_id = A.fact_id`, `lineage_id = A.lineage_id`, `version = A.version + 1`.
2. If `B.valid_from` is known, set `A.valid_to = B.valid_from` (exclusive); otherwise set `A.valid_to = B.recorded_at`.
3. Set `A.superseded_at = B.recorded_at`, `A.superseded_by_fact_id = B.fact_id`, `A.status = 'superseded'`.
4. Append `FACT_SUPERSEDED` with the prior values.
5. Append `FACT_ASSERTED` for `B`.

Facts are never deleted. The old row remains queryable via `as_known` before `B.recorded_at`.

### B5.6 Retraction vs. expiry vs. supersession

| Operation | Meaning | Valid time effect | Transaction time effect |
|---|---|---|---|
| **Retract** | We no longer believe it; it was wrong/withdrawn | Optionally close at retraction time | `superseded_at = now`; status `retracted` |
| **Expire** | It was true but is no longer | `valid_to` passes; status `expired` | Not necessarily superseded; row remains current-belief history |
| **Supersede** | A newer fact replaces it | Close at new fact's `valid_from` | `superseded_at = new.recorded_at`; status `superseded` |

## B6. Event types and payloads

Every event is appended with:

```python
event = {
    "event_id": ulid(),
    "project_id": project_id,
    "event_type": event_type,
    "aggregate_type": aggregate_type,
    "aggregate_id": aggregate_id,
    "actor": actor,
    "recorded_at": utc_now_iso(),
    "payload_json": canonical_json(payload),
}
prev_hash = last_event.hash or "GENESIS"
event["prev_hash"] = prev_hash
event["hash"] = sha256(prev_hash + "\n" + canonical_json(event_without_hash)).hexdigest()
```

`canonical_json`: `json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))`, UTF-8.

| Event type | Aggregate | Payload (minimum) |
|---|---|---|
| `PROJECT_CREATED` | project | `{name, root_path}` |
| `ENTITY_CREATED` | entity | `{entity_id, entity_type, label, norm_label}` |
| `ENTITY_ALIASED` | entity | `{entity_id, alias, norm_alias, source}` |
| `ENTITY_MERGED` | entity | `{survivor_id, merged_id, alias, method, confidence}` |
| `EVIDENCE_ATTACHED` | fact | `{fact_id, evidence_id, role, content_hash}` |
| `FACT_ASSERTED` | fact | full fact snapshot + `evidence_ids` |
| `FACT_CONFIRMED` | fact | `{fact_id, corroboration_count, evidence_ids}` |
| `FACT_CONTRADICTED` | fact | `{fact_id, conflicting_fact_id, rule}` |
| `CONFLICT_OPENED` | conflict | `{conflict_id, subject_id, predicate, scope_key, severity, member_fact_ids, detection_rule}` |
| `CONFLICT_RESOLVED` | conflict | `{conflict_id, winner_fact_id, loser_fact_ids, method, rationale, scores, model?, prompt_hash?, actor}` |
| `CONFLICT_DISMISSED` | conflict | `{conflict_id, rationale}` |
| `FACT_SUPERSEDED` | fact | `{old_fact_id, new_fact_id, old_valid_to, old_status, superseded_at, reason}` |
| `FACT_RETRACTED` | fact | `{fact_id, reason, prior_status, superseded_at}` |
| `FACT_EXPIRED` | fact | `{fact_id, valid_to, reason}` |
| `FACT_CORRECTED` | fact | `{old_fact_id, new_fact_id, field_changes}` |
| `PROJECTION_REBUILT` | project | `{from_seq, to_seq, schema_version}` |

## B7. JSON export schema (`memorymesh.graph.v1`)

MemoryMesh should export two artifacts:

1. **`memorymesh-graph.json`** — Graphify-compatible node-link graph plus a `memorymesh` metadata block.
2. **`memorymesh-facts.jsonl`** — one fact per line with embedded evidence, for portability and diffing.

### B7.1 Graph envelope

```json
{
  "directed": true,
  "multigraph": true,
  "graph": {
    "schema_version": 1,
    "memorymesh": {
      "schema_version": 1,
      "project_id": "proj_orbit",
      "generated_at": "2026-12-05T10:00:00.000000Z",
      "as_of_valid": "2026-12-05",
      "as_known": "2026-12-05T10:00:00.000000Z",
      "event_watermark": 1842,
      "include_contested": true
    }
  },
  "nodes": [],
  "links": [],
  "hyperedges": []
}
```

The top-level `schema_version` stays `1` for Graphify compatibility. MemoryMesh-specific versioning lives under `graph.memorymesh.schema_version`.

### B7.2 Node

```json
{
  "id": "ent_orbit_api",
  "label": "orbit-api",
  "file_type": "code",
  "source_file": "services/orbit-api/",
  "entity_type": "service",
  "aliases": ["orbit_api", "Orbit API"],
  "status": "active",
  "valid_from": "2023-06-01",
  "valid_to": null,
  "fact_count": 12,
  "contested": false,
  "community": 2,
  "community_name": "Orbit Platform"
}
```

Graphify-required compatibility fields (`id`, `label`, `file_type`, `source_file`) are always present; MemoryMesh fields are additive.

### B7.3 Link

```json
{
  "source": "ent_orbit_api",
  "target": "ent_postgresql",
  "relation": "uses_database",
  "fact_id": "fact_01J...",
  "lineage_id": "lin_01J...",
  "confidence": "EXTRACTED",
  "confidence_score": 0.92,
  "status": "superseded",
  "valid_from": "2024-01-15",
  "valid_to": "2026-03-02",
  "recorded_at": "2024-01-16T09:00:00.000000Z",
  "superseded_at": "2026-03-03T14:20:00.000000Z",
  "evidence_count": 2,
  "provenance": [
    {
      "evidence_id": "ev_01J...",
      "source_kind": "doc",
      "source_uri": "docs/adr/001-database.md",
      "source_location": "L12-L18",
      "content_hash": "sha256:...",
      "captured_at": "2024-01-16T08:55:00.000000Z"
    }
  ],
  "also_seen": [
    {
      "evidence_id": "ev_01J...",
      "source_kind": "commit",
      "source_uri": "commit:9f2c...",
      "source_location": null,
      "content_hash": "sha256:...",
      "captured_at": "2024-01-15T18:30:00.000000Z"
    }
  ]
}
```

`also_seen` is retained for compatibility and human familiarity; the canonical evidence is `provenance` / `fact_evidence`.

## B8. Mapping: Graphify → MemoryMesh

| Graphify | MemoryMesh | Rule |
|---|---|---|
| node `id` | `entity_id` | Re-key deterministically: `ent_` + hash of `(project, type, norm_label)`; preserve original in `attributes_json.graphify_id` |
| node `label` | `entities.label` | Direct |
| node `file_type` | `entities.entity_type` / `attributes` | `code` → `symbol` or `file` based on shape; keep original in attributes |
| node `source_file` | evidence `source_uri` | Create evidence per node provenance |
| edge `source`/`target` | `subject_id`/`object_entity_id` | Resolve through entity map |
| edge `relation` | `predicate` | Prefix structural relations: `code.calls`, `code.imports`, `code.inherits`, etc. |
| edge `confidence` | `confidence` tier + `confidence_score` | Map `EXTRACTED→0.95`, `INFERRED→score`, `AMBIGUOUS→0.4` (configurable) |
| edge `source_file`/`source_location` | evidence | One evidence record per edge location |
| edge `also_seen[*]` | additional evidence | `role='supports'` |
| hyperedge | `hyperedge` export or `fact` with `predicate='group.member_of'` | Keep as metadata; do not force into binary facts |
| `community` | optional `attributes.community` | Not a fact |
| `built_at_commit` | project metadata | Record as evidence/context |

**Critical modeling rule:** Graphify's structural edges (`calls`, `imports`) are **not** exclusive facts. Register their predicates with `cardinality='many'`, `conflict_mode='multi'`, so a service calling two functions never opens a conflict. Conflicts are for *exclusive* engineering claims (`uses_database`, `owned_by`, `deployed_on`, `status`).

## B9. Validation rules

A fact is rejected or downgraded if any of the following fail:

1. **Required fields:** `project_id`, `subject_id`, `predicate`, `object_kind`, `statement`, `valid_from`, `confidence`, `status`.
2. **Referential integrity:** `subject_id` and `object_entity_id` exist and are `active`.
3. **Object XOR:** exactly one of entity/literal/json is populated, matching `object_kind`.
4. **Time:** `valid_to > valid_from` when both present; `superseded_at >= recorded_at`; timestamps parse as UTC ISO-8601.
5. **Confidence:** `0.0 <= confidence <= 1.0`; `source_authority` likewise.
6. **Status transition:** only allowed transitions (see B4).
7. **Evidence:** at least one evidence row for `evidence_status='supported'`; otherwise `unverified` with a recorded reason.
8. **Predicate registry:** unknown predicates are auto-registered as `cardinality='many'`, `conflict_mode='multi'` and flagged in `attributes_json` (conservative default: do not create false conflicts).
9. **Scope:** `scope_key` must be a normalized, bounded string (e.g., `repo=orbit;env=production`).
10. **Hash chain:** on write, `prev_hash` must equal the latest event hash; on verify, recompute and compare.
11. **Idempotency:** reject an exact duplicate (`ingest_keys.key`) unless `force=true`.

## B10. Schema versioning

- `graph.memorymesh.schema_version` is an integer, starting at `1`.
- Additive fields are allowed within a major version.
- Renames or semantic changes require a new major version and a migration.
- Experimental fields use an `x_` prefix and are optional.
- Migrations live in `src/memorymesh/migrations/NNN_description.sql` and are applied in order.
- `projections_meta.schema_version` records the projection schema; `memorymesh rebuild` replays events into the current schema.

## B11. Example: one conflict over time

```
2024-01-16  FACT_ASSERTED   orbit-api uses_database PostgreSQL   valid 2024-01-15→?
2024-01-16  EVIDENCE_ATTACHED ADR-001
2026-02-10  FACT_ASSERTED   orbit-api uses_database MySQL        valid 2026-02-01→?
2026-02-10  CONFLICT_OPENED conflict cfl_1: PostgreSQL vs MySQL, severity high
2026-02-11  CONFLICT_RESOLVED winner MySQL (human, ADR-007), loser PostgreSQL superseded
2026-03-03  FACT_ASSERTED   orbit-api uses_database SQLite       valid 2026-03-01→?
2026-03-03  FACT_SUPERSEDED MySQL → SQLite
```

As-of queries:

| Query | Result |
|---|---|
| Now | SQLite |
| `as_of_valid=2025-06-01` | PostgreSQL |
| `as_known=2026-02-10` | PostgreSQL + MySQL **contested** (SQLite not yet recorded) |
| `as_known=2026-02-11` | MySQL (resolved) |
| `as_known=2024-01-16` | PostgreSQL |

This is exactly the behavior Graphify cannot express and MemoryMesh must deliver.

---

# Part C — Compatibility summary

| Concern | Graphify v1 | MemoryMesh v1 |
|---|---|---|
| Envelope | node-link JSON | Same, with `graph.memorymesh` block |
| Node identity | normalized string ID | `entity_id`, with original ID preserved |
| Edge identity | `(source, target, relation)` + `also_seen` | `fact_id` per assertion version |
| Provenance | `source_file`, `source_location`, `also_seen` | `evidence` table + `fact_evidence` |
| Confidence | 3 tiers + score | Same tiers + score + authority/corroboration |
| Time | none | bitemporal |
| Conflict | none (work-memory only) | first-class `conflicts` |
| History | replaced on rebuild | append-only events |
| Hyperedges | metadata | preserved in export; optional fact projection |

MemoryMesh should be able to **read** a Graphify `graph.json` without modification, and **write** a Graphify-compatible `graph.json` for visualization without requiring Graphify to understand the temporal extension (unknown fields are ignored by node-link consumers).
