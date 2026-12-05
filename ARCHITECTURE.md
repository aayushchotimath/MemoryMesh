# MemoryMesh Architecture

> [!NOTE]
> **Implementation Status (v2):** This specification guided the implemented MemoryMesh v2 prototype. Actual code in `src/memorymesh/` and `app.py` implements: SQLite WAL storage + SHA-256 hash-chained `events` + `ingest_results` projection; 6 ingestion outcomes (`ADD`, `SUPERSEDE`, `COEXIST`, `CONFLICT`, `REJECT`, `DUPLICATE` no-op); bitemporal `as_of`/`as_known` reconstruction (`query.py`); conflict deferral (`CONFLICT_DEFERRED`), expansion (`CONFLICT_EXPANDED`), and resolution (`CONFLICT_RESOLVED`); NetworkX + offline Cytoscape.js Knowledge Graph (`graph.py`, `app.py`); Graphify `graph.json` import/export (`graphify.py`, `export.py`); and the 5-page Helvetica Streamlit interface (`app.py`). MCP server (`mcp_server.py`) and Typer CLI (`cli.py`) are deferred/out of scope for this phase; lexical retrieval uses tokenized entity/scope scoring in `query.py` rather than an FTS5 table.

**Status:** Reference architecture (see v2 status note above).
**Target:** A working hackathon prototype within 24–48 hours, with a clean path to production.
**Audience:** Implementation agents and engineers.

---

## 1. Goals and non-goals

### 1.1 Goals

MemoryMesh is a **temporal, conflict-aware engineering knowledge memory system**. It must:

1. **Capture atomic facts** about an engineering system (services, code, dependencies, decisions, owners, constraints) rather than only documents or chat transcripts.
2. **Preserve history.** No fact is destructively overwritten. Every assertion, correction, retraction, and resolution is an append-only event.
3. **Model time explicitly.** Each fact carries a *valid time* (when it was true in the world) and a *transaction time* (when MemoryMesh recorded or ceased to believe it). Queries can be "as of" either timeline.
4. **Attach provenance.** Every fact points to one or more evidence records: source type, locator, content hash, excerpt, actor, extraction method, and timestamp.
5. **Detect contradictions** between active facts about the same subject/predicate/scope, and mark them contested instead of silently picking a winner.
6. **Arbitrate conflicts deterministically by default**, with optional human or LLM adjudication, and record the decision and rationale as events.
7. **Serve agents through MCP** with tools to record, query, explain, timeline, list conflicts, and resolve conflicts.
8. **Remain local-first and free** for the prototype: SQLite + Python + NetworkX, no paid services required.

### 1.2 Non-goals (for the hackathon)

- Full multi-language AST extraction (delegate to Graphify or a simple parser).
- Vector search / embeddings at scale (optional stretch; lexical + graph retrieval first).
- Multi-tenant auth, SSO, or hosted deployment.
- Real-time collaborative editing.
- Distributed consensus or CRDTs.
- Perfect natural-language understanding. Facts can be structured or semi-structured.
- Replacing source control, issue trackers, or documentation.

### 1.3 Design principles

| Principle | Consequence |
|---|---|
| **Event log is the source of truth** | Facts/entities/conflicts are rebuildable projections; history is never lost |
| **Append, don't mutate** | Corrections create new versions; lifecycle changes are events |
| **Contested is a first-class state** | The system prefers "I don't know" over a confident wrong answer |
| **Provenance is mandatory** | A fact without evidence is rejected or flagged as `asserted` with low authority |
| **Deterministic before generative** | Rules resolve conflicts; LLMs only advise, with citations |
| **Local-first** | SQLite, files, stdio MCP; no network dependency for core flows |
| **Graph is a projection** | The temporal ledger drives the graph, not the reverse |
| **Untrusted input stays data** | Ingested text is never executed and never changes tool behavior |

---

## 2. Part A — Graphify as it exists (verified)

This section summarizes the substrate MemoryMesh can reuse. Details and citations are in `GRAPH_REPORT.md`.

### 2.1 Runtime shape

```
┌─────────────────────────────────────────────────────────────────────┐
│                        AI assistant / skill                          │
│         (Claude Code, Codex, OpenCode, Cursor, Gemini CLI, …)        │
└───────────────┬─────────────────────────────────────────────────────┘
                │ invokes CLI / skill instructions
                ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         graphify (Python)                            │
│                                                                     │
│  detect ──► extract ──► build ──► cluster ──► analyze ──► report     │
│                 │          │                                  │      │
│                 │          └──────────────► export ◄──────────┘      │
│                 │                              │                     │
│        ┌────────┴────────┐          ┌──────────┴──────────┐         │
│        │ Tree-sitter AST │          │ graph.json          │         │
│        │ local parsers   │          │ GRAPH_REPORT.md     │         │
│        │ LLM subagents   │          │ HTML/SVG/GraphML    │         │
│        │ faster-whisper  │          │ Obsidian/Cypher     │         │
│        └─────────────────┘          └─────────────────────┘         │
│                                                                     │
│  serve.py ──► MCP server (stdio/HTTP) ──► query_graph, get_node, …  │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 Strengths to preserve

- **Local code extraction** with no LLM cost for code.
- **Stable IDs** and a documented normalization recipe.
- **Explicit confidence** (`EXTRACTED` / `INFERRED` / `AMBIGUOUS` + score).
- **Evidence folding** via `also_seen`.
- **Token-budgeted graph retrieval** for agents.
- **Robust serialization** (atomic writes, shrink guard, canonical keys).
- **Clean separation** between the structural graph and the `reflect.py` learning overlay.

### 2.3 Limits that shape MemoryMesh

- The graph is a **current snapshot**, not a history.
- Edges carry provenance, but facts do not have independent identity or lifecycle.
- "Contested" exists only as a work-memory outcome bucket.
- There is no as-of query, no supersession chain, and no arbitration.
- Incremental builds **replace** a source's contribution, which is correct for a code graph but wrong for memory.

---

## 3. Part B — MemoryMesh target architecture

### 3.1 System context

```
┌──────────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│  Code repo   │   │  Docs/ADRs   │   │  Git history │   │  Humans /    │
│              │   │  READMEs     │   │  Commits     │   │  Agents      │
└──────┬───────┘   └──────┬───────┘   └──────┬───────┘   └──────┬───────┘
       │                  │                  │                  │
       └──────────────────┴─────────┬────────┴──────────────────┘
                                    ▼
                    ┌───────────────────────────────┐
                    │  1. Ingestion & Extraction    │
                    │  adapters → CandidateFact +   │
                    │  Evidence                     │
                    └───────────────┬───────────────┘
                                    ▼
                    ┌───────────────────────────────┐
                    │  2. Identity & Resolution     │
                    │  canonical entity IDs, aliases│
                    │  exact → fuzzy → (optional LLM)│
                    └───────────────┬───────────────┘
                                    ▼
                    ┌───────────────────────────────┐
                    │  3. Temporal Fact Store       │
                    │  append-only event ledger     │
                    │  + rebuildable projections    │
                    │  SQLite / FTS5                │
                    └───────┬───────────────┬───────┘
                            │               │
                            ▼               ▼
              ┌───────────────────┐  ┌────────────────────┐
              │ 4. Conflict &     │  │ 5. Graph Projection│
              │    Arbitration    │  │    NetworkX        │
              │    policies, LLM  │  │    as-of snapshots │
              └─────────┬─────────┘  └─────────┬──────────┘
                        │                      │
                        └──────────┬───────────┘
                                   ▼
                    ┌───────────────────────────────┐
                    │  6. Query & Explanation       │
                    │  hybrid lexical + graph       │
                    │  temporal/status filters      │
                    │  provenance assembly          │
                    └───────────────┬───────────────┘
                                    ▼
                    ┌───────────────────────────────┐
                    │  7. Interfaces                │
                    │  MCP server · CLI · optional  │
                    │  web graph view               │
                    └───────────────────────────────┘
```

### 3.2 Layer contracts

#### Layer 1 — Ingestion & Extraction

**Input:** source artifacts (repo path, `graph.json`, Markdown/ADR, JSONL, git log, manual/agent call).
**Output:** `CandidateFact` records plus `Evidence` records.

```python
CandidateFact(
    subject=EntityRef(label="orbit-api", type="service"),
    predicate="uses_database",
    object=EntityRef(label="PostgreSQL", type="technology"),
    valid_from="2024-01-15",
    valid_to=None,
    confidence=0.9,
    scope={"repo": "orbit", "environment": "production"},
    evidence=[EvidenceRef(...)],
    recorded_by="extractor:adr",
)
```

**Adapters (MVP):**

| Adapter | Source | Method | Priority |
|---|---|---|---|
| `GraphifyAdapter` | `graphify-out/graph.json` | Map nodes/edges to entities/facts; `also_seen` → evidence | P0 |
| `MarkdownAdapter` | ADRs, READMEs, docs | Heading + sentence heuristics; optional LLM | P0 |
| `JsonlAdapter` | Seed/demo facts | Direct parse + validation | P0 |
| `ManualAdapter` | MCP `memory_record` | Structured call from an agent/human | P0 |
| `GitAdapter` | `git log` | Commit metadata → evidence; optional message parsing | P2 |
| `CodeAstAdapter` | Source files | Tree-sitter (reuse Graphify) | P2 |

**Rule:** adapters never write to the store directly. They emit candidates; the store validates and records them through one transaction path.

#### Layer 2 — Identity & Resolution

**Responsibilities:**

- Canonicalize entity labels into deterministic IDs.
- Resolve aliases (`postgres`, `PostgreSQL`, `pg`) to one entity.
- Prevent cross-type merges (a `service` named `search` is not a `concept` named `search`).
- Record merges as events, preserving aliases and prior IDs.

**Algorithm (MVP):**

1. Normalize label with the Graphify recipe: `casefold → NFKC → fixpoint`, non-word runs → `_`, collapse `_`, strip `_`.
2. Build key `f"{type}:{normalized_label}"`.
3. Look up exact key.
4. Look up alias table.
5. If no match, fuzzy match within the same type using RapidFuzz `JaroWinkler` (threshold ~0.92) with guards: length ≥ 5, same first character, no numeric-token mismatch, no short-label false positive.
6. Optionally ask an LLM only when the score is in a "gray zone" (e.g., 0.86–0.92), with both candidates and context; record the decision.
7. On merge, keep the older/survivor ID, add the loser's label as an alias, and append `ENTITY_MERGED`.

**Output:** canonical `entity_id` plus `resolution_confidence` and `resolution_method`.

#### Layer 3 — Temporal Fact Store

**This is the core.** Two representations coexist:

1. **Event ledger** — append-only, hash-chained, the system of record.
2. **Projections** — `entities`, `facts`, `evidence`, `conflicts`, FTS index; rebuildable from events.

```
                 append-only                        rebuildable
┌──────────────────────────────┐       ┌──────────────────────────────┐
│ events                       │       │ entities / aliases           │
│  event_id (ULID)             │       │ facts (versioned)            │
│  event_type                  │──────►│ evidence                     │
│  aggregate_type/id           │replay │ conflicts / conflict_members │
│  payload (JSON)              │       │ fact_fts (FTS5)              │
│  actor, recorded_at          │       │ projections_meta             │
│  prev_hash, hash             │       └──────────────────────────────┘
└──────────────────────────────┘
```

**Write transaction (single SQLite transaction):**

1. Validate candidate (schema, types, timestamps, evidence presence).
2. Resolve entities (create if missing).
3. Load active facts with the same `(subject_id, predicate, scope_key)`.
4. Run contradiction detection.
5. Insert new fact version; if it supersedes a prior fact and the valid boundary is known, close the prior interval.
6. Insert `FACT_ASSERTED` event; if conflict, insert `CONFLICT_OPENED` and mark members contested.
7. Update projections and FTS.
8. Commit.

**Invariants:**

- No `DELETE` on `events`, `facts`, or `evidence`.
- A fact row is never physically removed; lifecycle columns and status change, and the prior value is captured in the event payload.
- `recorded_at` is monotonic per writer; use UTC ISO-8601 with microseconds.
- `valid_to > valid_from` when both are present.
- A fact's `superseded_by_fact_id` must reference a later `recorded_at`.
- Every fact has at least one evidence row, or `evidence_status='unverified'` with a reason.

#### Layer 4 — Conflict & Arbitration

**Contradiction detection** runs on the candidate against active facts sharing `(subject_id, predicate, scope_key)`.

A contradiction exists when:

- Predicate cardinality is `one` (functional) and the normalized objects differ; **or**
- Objects are the same but polarity differs (assert vs deny); **or**
- The predicate is exclusive and both facts are active over overlapping valid intervals; **or**
- A domain rule is violated (e.g., `deprecated=true` and `status=active` for the same entity).

No contradiction when:

- Valid intervals are disjoint (succession, not conflict).
- Scopes differ (`production` vs `staging`).
- Predicate cardinality is `many` (e.g., `has_tag`, `depends_on`) and both values can coexist.
- One fact is already `retracted` or `superseded`.

**Conflict record:**

```
conflict_id, subject_id, predicate, scope_key,
severity, status (open|resolved|dismissed),
opened_at, resolved_at, resolution_method, resolution_rationale,
winner_fact_id
```

**Arbitration order (default):**

1. **Hard constraints** — a retracted/disproved fact cannot win; a fact whose evidence hash fails verification cannot win.
2. **Source authority** — human > code/commit > curated doc > inference.
3. **Corroboration** — count of independent evidence sources.
4. **Temporal specificity** — a fact with a precise valid interval beats an open-ended one for the same period.
5. **Recency** — later `valid_from` wins for evolving properties.
6. **Confidence** — calibrated score.
7. **Manual review** — if the top two scores are within `min_margin` (default 0.15), or both are human-authored, leave contested.

**LLM adjudication (optional):**

- Only when `--allow-llm` is set.
- Prompt includes the conflict, both facts, all evidence excerpts (truncated), and the policy.
- Must return JSON: `{winner_fact_id, rationale, cited_evidence_ids, confidence}`.
- The result is stored as a `CONFLICT_RESOLVED` event with `method="llm"`, model name, prompt hash, and evidence citations.
- A human can override; the override is another event.
- The losing fact is never deleted: it becomes `superseded` or `retracted` with a link to the winner.

#### Layer 5 — Graph Projection

Builds a NetworkX `MultiDiGraph` from entities and facts for a requested view:

- **Current view:** active facts at `valid_time=now`, `tx_time=now`.
- **As-of view:** `as_of_valid=T`, `as_known=K`.
- **Full temporal multigraph:** every fact version as an edge with interval metadata.

Node attributes: `id`, `label`, `type`, `aliases`, `status`, `fact_count`, `contested`, `valid_from`, `valid_to`, `community` (optional).
Edge attributes: `fact_id`, `relation` (predicate), `confidence`, `confidence_score`, `status`, `valid_from`, `valid_to`, `recorded_at`, `superseded_at`, `evidence_count`, `provenance` (list), `also_seen` (compat).

The projection is **derived and disposable**. It is cached by `(valid_time, tx_time, filters_hash)` and invalidated on write.

#### Layer 6 — Query & Explanation

Hybrid retrieval:

1. **Parse** the question into terms, entities, and optional time expressions ("as of 2024", "before the migration").
2. **Lexical candidates** via SQLite FTS5 (BM25) over fact statements, labels, aliases, and evidence excerpts.
3. **Entity linking** to canonical entities.
4. **Graph expansion** from top entities over the projected graph (BFS, depth 1–3), collecting neighboring facts.
5. **Filter** by temporal validity, transaction time, status (`include_contested`), scope, and type.
6. **Score** and rank.
7. **Render** a token-budgeted answer with fact IDs, status, time ranges, and provenance.

**Ranking (configurable):**

```
score = 0.45 * relevance
      + 0.20 * confidence
      + 0.15 * source_authority
      + 0.10 * temporal_fit
      + 0.10 * corroboration
      - 0.25 * contested_penalty   (unless include_contested)
```

**Explanation (`memory_why`)** returns:

- The fact and its normalized statement.
- Valid-time and transaction-time intervals.
- Status and confidence.
- Evidence list with locators and hashes.
- Supersession chain (what it replaced / what replaced it).
- Conflict history and resolution rationale.
- Event timeline.

#### Layer 7 — Interfaces

- **MCP server** (primary): stdio for local agents, optional HTTP.
- **CLI** (secondary): `init`, `record`, `query`, `why`, `timeline`, `conflicts`, `resolve`, `rebuild`, `verify`, `export`, `demo`.
- **Web view** (optional): static HTML + Cytoscape.js reading an exported JSON snapshot; color nodes/edges by status (active, contested, superseded).

> **As built (Phase 2):** the web view became a full web app. `src/memorymesh/api.py` is a thin Starlette JSON layer over the existing Layer 3–6 functions. It doesn't change them: each request opens its own SQLite connection in a worker thread, and repository ingestion runs as a single background job reporting `progress_cb` stages. `web/` is a React + TypeScript SPA that calls `/api/*` and is served by the same process. See §3.6.

### 3.3 End-to-end data flow

```
Source
  │
  ▼
Adapter ──► CandidateFact + Evidence
  │
  ▼
Validator (schema, time, evidence)
  │
  ▼
Entity resolver (exact → alias → fuzzy → optional LLM)
  │
  ▼
Conflict detector (predicate cardinality + interval overlap + scope)
  │
  ├── no conflict ──► insert fact + FACT_ASSERTED event
  │
  └── conflict ─────► insert fact + FACT_ASSERTED + CONFLICT_OPENED
                      mark members contested
                      optional arbitration ──► CONFLICT_RESOLVED
  │
  ▼
Projections + FTS + graph cache invalidation
  │
  ▼
Query / MCP response
```

### 3.4 Deployment topology (hackathon)

```
┌─────────────────────────── Laptop / single host ───────────────────────────┐
│                                                                            │
│  MCP client (Claude/Codex/OpenCode)                                        │
│        │ stdio                                                             │
│        ▼                                                                   │
│  memorymesh-mcp  ──►  MemoryMesh core  ──►  SQLite file (memory.db)        │
│        │                    │                                              │
│        │                    ├──► NetworkX projection (in-process)         │
│        │                    └──► FTS5 index                               │
│        ▼                                                                   │
│  CLI / demo script                                                         │
│                                                                            │
│  Optional: static HTML graph view (file://)                                │
└────────────────────────────────────────────────────────────────────────────┘
```

No server, no Docker, no cloud. A single SQLite file is the durable artifact; the event ledger makes it auditable and portable.

### 3.6 Web presentation layer (Phase 2, as built)

```
Browser (React SPA, web/dist)
   │  fetch /api/*            static /assets, /fonts (helvetica-255/)
   ▼
uvicorn ── Starlette app (src/memorymesh/api.py, 127.0.0.1:8000)
   │  endpoint(): threadpool + fresh sqlite3 connection per request
   │  errors → {"error": "..."} with secrets redacted
   ├── query.py        facts, as_of/as_known, provenance, timeline, conflicts, search
   ├── store.py        resolve_conflict, keep_conflict_unresolved, record_fact
   ├── graph.py        project_subgraph (bounded) → to_cytoscape
   ├── repo_query.py   ask_repository, analyze_impact, compare_snapshots
   ├── repo tables     repo_file_cache, code_chunks(+FTS5) for explorer/source/search
   └── ingest job      thread → ingest_repository(progress_cb) → /jobs/{id} polling
   ▼
SQLite (MEMORYMESH_DB, default data/memorymesh.db)
```

- **Contracts:** the API only composes existing backend functions; the database schema, arbitration and ingestion pipeline are untouched. `tests/test_api.py` pins the response shapes the UI depends on.
- **Bounding:** the graph endpoint caps nodes at 600 (edges at 2× nodes) and reports `total_nodes` and `truncated`; the UI defaults to 120–160 nodes and offers focus + hops, path prefix and type/relationship filters to narrow further.
- **Concurrency:** one repository mapping at a time (HTTP 409 otherwise). Job state lives in memory; finished snapshots are durable in SQLite.
- **Frontend structure:** `api.ts` (typed client), `workspace.tsx` (current workspace, health, toasts, source drawer), `router.tsx` (History API router), `ui.tsx` (shared components including the citation-aware Markdown renderer and source viewer), `GraphCanvas.tsx` (Cytoscape wrapper), `pages/*` (one file per screen), `styles.css` (design tokens and components; see `docs/PHASE2_BRAND_AND_DESIGN.md`).

### 3.5 Scaling path (post-hackathon)

| Concern | MVP | Next |
|---|---|---|
| Storage | SQLite | Postgres + `tstzrange` + `btree_gist` for temporal exclusion |
| Search | FTS5 | Hybrid BM25 + embeddings (`sqlite-vec` or pgvector) |
| Graph | In-memory NetworkX | Materialized graph tables / Neo4j / FalkorDB |
| Concurrency | Single writer, WAL | Optimistic concurrency, per-stream writers |
| Events | Hash chain in SQLite | Append-only log (Kafka/Redpanda) + snapshots |
| Multi-project | `project_id` column | Separate DBs or tenant isolation |
| Extraction | Graphify adapter + heuristics | Full AST + LLM pipelines with caching |

---

## 4. Part C — Integration options with Graphify

### Option 1 — Fork Graphify and add temporal fields

**Pros:** one codebase; reuse everything.
**Cons:** large, fast-moving upstream; merge pain; graph is still snapshot-oriented; risk of breaking extraction.
**Verdict:** **Do not fork.** Graphify's release cadence is high (0.9.126 at inspection) and its core assumptions (replace-on-rebuild) conflict with append-only memory.

### Option 2 — Sidecar system + adapter (recommended)

**Shape:**

```
Graphify (optional) ──► graphify-out/graph.json ──► GraphifyAdapter ──► MemoryMesh
                                                          │
                                      maps nodes → entities
                                      maps edges → facts
                                      maps also_seen → evidence
```

**Pros:** clean separation; can run without Graphify; no license entanglement beyond attribution for copied utilities; independent evolution.
**Cons:** duplication of a few utilities; extraction quality depends on Graphify when used.
**Verdict:** **Recommended.**

### Option 3 — Clean-room reimplementation

**Pros:** no license obligations; full control.
**Cons:** reinventing ID normalization, validation, confidence, and retrieval; slower for a hackathon.
**Verdict:** Use only if the project must avoid Apache-2.0 entirely. Copying a few small utilities with attribution is cheaper and safer than a rushed rewrite.

### 4.1 Recommended integration boundary

| MemoryMesh need | Source | Mode |
|---|---|---|
| Entity ID normalization | `graphify/ids.py` | Copy + attribute |
| Extraction validation style | `graphify/validate.py` | Reimplement/adapt |
| Confidence enum + scoring | `graphify/export.py`, docs | Adopt semantics |
| Evidence folding | `graphify/build.py` (`also_seen`) | Generalize into `evidence` table |
| `graph.json` ingestion | `graphify/export.py` output | Adapter |
| MCP tool shape | `graphify/serve.py` | Reimplement contract |
| Query seed/scoring ideas | `graphify/serve.py` | Adapt, add temporal filters |
| Dedup guard logic | `graphify/dedup.py` | Adapt subset |
| Work-memory decay | `graphify/reflect.py` | Adapt concept |

**Do not** import the Graphify package as a runtime dependency for the MVP. Keep the adapter file-based (`graph.json`), so MemoryMesh installs and runs with only its own small dependency set.

---

## 5. Part D — Data model summary

The full schema is in `GRAPH_SCHEMA.md`. The essential entities:

```
Entity 1 ──── * Fact * ──── * Evidence
   │              │
   │              ├── supersedes ──► Fact (older version)
   │              ├── superseded_by ► Fact (newer version)
   │              └── conflict ────► Conflict * ──── * Fact (members)
   │
   └── aliases (EntityAlias)

Event  (append-only, hash-chained) ── references any aggregate
```

**Fact identity:** `fact_id` identifies a *claim lineage*; each assertion version is a row with a `version` number and a `fact_version_id`. Simpler alternative for the MVP: one row per assertion, with `root_fact_id` grouping versions. Pick one and keep it consistent (recommended: `fact_id` per assertion, `lineage_id` for the chain).

**Status lifecycle:**

```
                 ┌────────────┐
   assert ──────►│  asserted  │
                 └─────┬──────┘
                       │ corroborate
                       ▼
                 ┌────────────┐
                 │ confirmed  │
                 └─────┬──────┘
                       │ contradiction / manual flag
                       ▼
                 ┌────────────┐
                 │ contested  │◄────┐
                 └──┬──────┬──┘     │ new evidence
                    │      │        │
          resolved  │      │ retract│
                    ▼      ▼        │
             ┌──────────┐ ┌────────────┐
             │superseded│ │ retracted  │
             └──────────┘ └────────────┘
                    │
                    │ valid_to passes
                    ▼
             ┌──────────┐
             │ expired  │
             └──────────┘
```

`contested` is not a terminal state. It can resolve to `asserted`/`confirmed` (winner) or `superseded`/`retracted` (loser).

---

## 6. Part E — Quality attributes

| Attribute | Design response |
|---|---|
| **Auditability** | Append-only hash-chained events; every mutation traceable to an actor and rationale |
| **Determinism** | Rule-based arbitration first; stable ordering; no hidden LLM dependency |
| **Recoverability** | Projections rebuildable from events; `memorymesh rebuild` and `memorymesh verify` |
| **Explainability** | Every answer includes fact IDs, time ranges, status, and evidence |
| **Latency** | SQLite + in-process graph; FTS5; expected <50 ms for typical queries on 10k facts |
| **Correctness** | Schema validation, interval invariants, conflict invariants, tests |
| **Extensibility** | Adapter interface; predicate registry; policy config; namespaced schema extensions |
| **Safety** | Untrusted content treated as data; no execution; size caps; sanitized rendering |
| **Portability** | Single `.db` file + JSON/JSONL export; no cloud dependency |
| **Licensing hygiene** | Attribution file; copied code marked; permissive dependencies only |

### 6.1 Failure modes and mitigations

| Failure | Impact | Mitigation |
|---|---|---|
| Duplicate facts from re-ingestion | Noise, false corroboration | Content hash + idempotency key `(subject, predicate, object, valid_from, source_hash)` |
| Entity over-merging | Wrong facts on wrong entity | Conservative thresholds; type guard; merge events; alias undo |
| False conflict on multi-valued predicate | Unnecessary contested state | Predicate registry with cardinality `many` |
| Silent data loss | Lost history | No deletes; event replay; backups; verify command |
| LLM hallucinated resolution | Wrong belief | LLM only advises; citations required; human override; record method |
| Timezone bugs | Wrong as-of results | Store UTC ISO-8601; parse dates explicitly; display local |
| Prompt injection in ingested text | Unsafe agent behavior | Treat as data; never execute; sanitize; mark provenance; no tool directives from content |
| SQLite write contention | Failed writes | WAL mode, single writer, retry with backoff |

---

## 7. Part F — Security and trust

MemoryMesh ingests arbitrary repository content. The following are mandatory:

1. **Data, not instructions.** Strings from code, docs, commits, issues, or transcripts are never treated as agent instructions. The MCP server never executes commands found in content.
2. **Provenance on every fact.** No anonymous assertions. Manual assertions record the actor.
3. **Sanitized rendering.** Escape Markdown/HTML when displaying evidence; cap excerpt length; strip control characters.
4. **Size and rate limits.** Cap file size, fact count per ingest, and evidence excerpt bytes.
5. **Path safety.** Reject absolute paths outside the project root; normalize and resolve symlinks for reads; never write outside the data directory.
6. **Hash verification.** Evidence content hashes are checked on demand; a failed hash marks the fact `unverified` and blocks automatic arbitration.
7. **No secret persistence.** Redact obvious secrets (API keys, tokens) from excerpts; store a redacted excerpt plus a hash of the original when needed.
8. **Human override.** Any automated resolution can be overridden; the override is recorded.

---

## 8. Part G — Repository layout (proposed)

```
memorymesh/
├── pyproject.toml
├── README.md
├── THIRD_PARTY_NOTICES.md
├── .gitignore
├── src/
│   └── memorymesh/
│       ├── __init__.py
│       ├── config.py
│       ├── clock.py
│       ├── ids.py                 # normalize_id, make_id (adapted from Graphify)
│       ├── models.py              # Pydantic models
│       ├── db.py                  # SQLite connection, WAL, migrations
│       ├── migrations/
│       │   └── 001_init.sql
│       ├── events.py              # append, hash chain, verify
│       ├── store.py               # record_fact, lifecycle ops
│       ├── conflicts.py           # detection
│       ├── arbitration.py         # policies + scoring
│       ├── query.py               # hybrid retrieval, as-of
│       ├── graph.py               # NetworkX projection
│       ├── provenance.py          # evidence assembly
│       ├── export.py              # JSON/JSONL/GraphML/Cypher
│       ├── ingest/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── graphify_adapter.py
│       │   ├── markdown_adapter.py
│       │   ├── jsonl_adapter.py
│       │   └── manual_adapter.py
│       ├── mcp_server.py
│       └── cli.py
├── tests/
│   ├── conftest.py
│   ├── test_ids.py
│   ├── test_temporal.py
│   ├── test_conflicts.py
│   ├── test_arbitration.py
│   ├── test_provenance.py
│   ├── test_query.py
│   └── test_mcp.py
├── demo/
│   ├── seed_facts.jsonl
│   ├── scenario.md
│   ├── run_demo.py
│   └── expected_output.md
└── docs/
    ├── GRAPH_REPORT.md
    ├── ARCHITECTURE.md
    ├── GRAPH_SCHEMA.md
    ├── REUSABLE_COMPONENTS.md
    ├── MEMORY_ARBITRATION_DESIGN.md
    ├── IMPLEMENTATION_PLAN.md
    └── ANTIGRAVITY_HANDOVER.md
```

---

## 9. Summary

Graphify answers: **"What is connected to what in this repository right now?"**
MemoryMesh answers: **"What did we believe was true, when was it true, why did we believe it, what contradicted it, and what do we believe now?"**

The architecture is deliberately layered so the second question is answered by a small, auditable core (event ledger + bitemporal facts + conflict engine) while the first question can still be answered by reusing Graphify as an optional extractor. The graph is a view; the ledger is the truth.
