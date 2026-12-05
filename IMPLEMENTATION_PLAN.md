# Implementation Plan

> [!NOTE]
> **Implementation Status (v2):** Originally authored as the pre-build plan for the Orbit scenario. The implemented repository delivers the **Atlas** scenario (`demo/seed_atlas.jsonl`, `demo/run_demo.py`, `scripts/seed_demo.py`), a 5-page Helvetica Streamlit UI (`app.py`) with offline Cytoscape.js graph projection, 6 outcomes including `DUPLICATE`, bitemporal snapshot comparisons, Graphify import/export, and 39 passing `pytest` tests (`py -m pytest -q`). MCP integration (`mcp_server.py`) and Typer CLI (`cli.py`) are out of scope for this phase.

**Goal:** A working, demoable MemoryMesh prototype by tomorrow, with a clean path to a real system.

**Constraint:** The current Windows environment does **not** have Python on `PATH` (only the Windows Store alias; `python --version` fails). Node.js v24.22.1 and Git 2.54.0 are available. The plan therefore includes a Python bootstrap and a fallback.

**Recommendation:** Use **Python 3.12 + `uv` + SQLite + NetworkX + MCP**. Python is the right choice because Graphify is Python, the temporal/relational logic is concise, and the official MCP SDK is mature. `uv` installs and manages Python without requiring a global PATH change.

---

## 1. Scope

### 1.1 Must have (demo-critical)

- SQLite schema with bitemporal facts, evidence, events, conflicts.
- Append-only event log with hash chain and `verify` command.
- `record_fact` with entity resolution, evidence linking, idempotency.
- Temporal queries: current, as-of valid, as-known.
- Conflict detection for value/polarity/cardinality on exclusive predicates.
- Deterministic arbitration with a policy file; manual resolution.
- Graph projection (NetworkX) and Graphify-compatible JSON export.
- MCP server with record/query/why/timeline/conflicts/resolve/stats.
- CLI with init, seed, query, why, timeline, conflicts, resolve, export, rebuild, verify.
- Demo dataset + scripted scenario + expected output.
- Tests for temporal correctness, conflicts, provenance, idempotency, hash chain.

### 1.2 Should have

- Markdown/ADR adapter (heuristic).
- Graphify `graph.json` adapter.
- Static HTML graph view (Cytoscape.js via CDN).
- `memory_stats` and a belief-update report.
- LLM adjudication stub (disabled by default).

### 1.3 Could have (stretch)

- FTS5-assisted entity linking.
- Simple embedding search (`sqlite-vec`) for paraphrases.
- Git log adapter.
- Tree-sitter AST adapter.
- Community clustering (NetworkX Louvain).
- Conflict severity dashboard.

### 1.4 Won't have (explicitly out)

- Authentication, multi-tenant hosting, cloud deployment.
- Full AST extraction across languages.
- Real-time collaboration.
- Automatic LLM extraction of every doc.
- Perfect NLU or open-domain question answering.

---

## 2. Stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Graphify ecosystem, concise data logic, MCP SDK |
| Env manager | `uv` | Installs Python without PATH surgery; fast, lockfile-friendly |
| Storage | SQLite (stdlib `sqlite3`) | Zero-setup, transactional, FTS5, portable single file |
| Models | Pydantic v2 | Validation, JSON schema, clear errors |
| Graph | NetworkX | Projection, BFS, export compatibility |
| Fuzzy match | RapidFuzz | Entity resolution guards |
| Dates | python-dateutil | Partial/relative date parsing |
| MCP | official `mcp` Python SDK | stdio transport for Claude/Codex/OpenCode |
| CLI | Typer + Rich | Fast, readable demo output |
| Tests | pytest | Fixtures, parametrization |
| Lint/type | ruff + mypy | Catch schema drift early |
| Graph UI | Cytoscape.js (CDN) | Free, no build step |
| Optional LLM | Ollama or Gemini free tier | Only for adjudication demo; disabled by default |

**All dependencies are free and permissively licensed** (see `REUSABLE_COMPONENTS.md`).

---

## 3. Bootstrap (Windows PowerShell)

### 3.1 Install `uv` (recommended)

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Close and reopen the terminal, then:

```powershell
uv --version
uv python install 3.12
uv python list
```

### 3.2 Create the project

```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh
uv init --package --name memorymesh --python 3.12 .
uv venv --python 3.12
```

If `uv init` refuses because the directory has files, create the structure manually (see §4) and write `pyproject.toml` yourself.

### 3.3 Install dependencies

```powershell
uv add networkx pydantic rapidfuzz python-dateutil mcp typer rich
uv add --dev pytest pytest-cov ruff mypy
```

Or, if `pyproject.toml` is already written:

```powershell
uv sync --extra dev
```

### 3.4 Verify

```powershell
uv run python -c "import sys, sqlite3, networkx, pydantic, mcp; print(sys.version); print(sqlite3.sqlite_version)"
uv run pytest -q
```

### 3.5 Fallback if `uv` is unavailable

```powershell
winget install --id Python.Python.3.12 -e --source winget
```

Then reopen the terminal and use the launcher:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install networkx pydantic rapidfuzz python-dateutil mcp typer rich
python -m pip install pytest pytest-cov ruff mypy
```

If execution policy blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### 3.6 Last-resort fallback (Node/TypeScript)

If Python cannot be installed in time, a reduced prototype is possible with Node 24:

- `better-sqlite3` (MIT) for storage
- `@modelcontextprotocol/sdk` (MIT) for MCP
- `commander` (MIT) for CLI
- Reimplement `normalize_id` (~50 lines) and skip the Graphify adapter

This loses direct Graphify code reuse but still demonstrates temporal facts, conflicts, and provenance. Treat it as a contingency, not the plan.

---

## 4. Project structure

```
C:\Users\Aayush\Desktop\MemoryMesh\
├── GRAPH_REPORT.md
├── ARCHITECTURE.md
├── GRAPH_SCHEMA.md
├── REUSABLE_COMPONENTS.md
├── MEMORY_ARBITRATION_DESIGN.md
├── IMPLEMENTATION_PLAN.md
├── ANTIGRAVITY_HANDOVER.md
├── pyproject.toml
├── README.md
├── THIRD_PARTY_NOTICES.md
├── LICENSE
├── .gitignore
├── policies.yaml
├── src/
│   └── memorymesh/
│       ├── __init__.py
│       ├── config.py
│       ├── clock.py
│       ├── ids.py
│       ├── models.py
│       ├── validation.py
│       ├── db.py
│       ├── migrations/
│       │   └── 001_init.sql
│       ├── events.py
│       ├── store.py
│       ├── conflicts.py
│       ├── arbitration.py
│       ├── query.py
│       ├── graph.py
│       ├── provenance.py
│       ├── export.py
│       ├── ingest/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── jsonl_adapter.py
│       │   ├── markdown_adapter.py
│       │   └── graphify_adapter.py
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
│   ├── test_events.py
│   └── test_mcp.py
├── demo/
│   ├── seed_facts.jsonl
│   ├── scenario.md
│   ├── run_demo.py
│   └── expected_output.md
└── data/
    └── memory.db          # generated; gitignored
```

---

## 5. `pyproject.toml`

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "memorymesh"
version = "0.1.0"
description = "Temporal, conflict-aware engineering knowledge memory"
readme = "README.md"
requires-python = ">=3.11"
license = { text = "Apache-2.0" }
dependencies = [
  "networkx>=3.4",
  "pydantic>=2.7",
  "rapidfuzz>=3.9",
  "python-dateutil>=2.9",
  "mcp>=1.2",
  "typer>=0.12",
  "rich>=13.7",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.0",
  "pytest-cov>=5.0",
  "ruff>=0.5",
  "mypy>=1.10",
]

[project.scripts]
memorymesh = "memorymesh.cli:app"
memorymesh-mcp = "memorymesh.mcp_server:main"

[tool.hatch.build.targets.wheel]
packages = ["src/memorymesh"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.mypy]
python_version = "3.11"
strict = true
```

---

## 6. Build order and acceptance criteria

Each step ends with something runnable. Do not build the UI before the store works.

### Step 0 — Skeleton (30 min)

- Create directories, `pyproject.toml`, `README.md`, `.gitignore`, `LICENSE`, `THIRD_PARTY_NOTICES.md`.
- `uv sync --extra dev`.
- **Acceptance:** `uv run python -c "import memorymesh"` succeeds.

### Step 1 — Database + migrations (1.5 h)

- `db.py`: connect with `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; row_factory=sqlite3.Row`.
- `migrations/001_init.sql`: all tables from `GRAPH_SCHEMA.md` §B3.
- `init_db(path)` applies migrations idempotently; `schema_migrations` tracks versions.
- `init` also inserts a default project row (`project_id='default'`, `name='default'`) so entities/facts have a valid foreign key. Accept an optional `--project-id` / `--project-name` on the CLI.
- **Acceptance:** `uv run memorymesh init --db data/memory.db` creates the file and the default project; re-running is a no-op.

### Step 2 — Models + IDs (1 h)

- Pydantic models: `EntityRef`, `CandidateFact`, `EvidenceIn`, `FactOut`, `ConflictOut`.
- `ids.py`: `normalize_id`, `make_id`, `entity_key(type, label)`, `ulid()`.
- `ids.py` adapted from Graphify with attribution header.
- **Acceptance:** unit tests for Unicode (`İ`, CJK, accents), idempotency, entity key stability.

### Step 3 — Event log + hash chain (1.5 h)

- `events.py`: `append_event(conn, ...)`, `last_hash`, `verify_chain`, `canonical_json`.
- `event_hash = sha256(prev_hash + "\n" + canonical_json(event_without_hash))`.
- `memorymesh verify` walks the chain and reports the first break.
- **Acceptance:** append 100 events, verify passes; tamper one payload, verify fails at the right seq.

### Step 4 — Store: record fact + evidence (2 h)

- `store.record_fact(conn, candidate, actor)`:
  - validate
  - resolve/create subject and object entities (exact → alias → fuzzy)
  - compute idempotency key; no-op or attach evidence on duplicate
  - insert evidence rows + links
  - insert fact
  - append `FACT_ASSERTED` + `EVIDENCE_ATTACHED`
  - update FTS
- **Acceptance:** record 3 facts; query the DB; re-record the same facts → 0 new facts, 0 duplicate evidence.

### Step 5 — Temporal queries (1.5 h)

- `query.current_facts`, `query.facts_as_of_valid`, `query.facts_as_known`, `query.timeline`.
- Use the SQL patterns in `GRAPH_SCHEMA.md` §B5.
- `fact_status_history` writes on every lifecycle change.
- **Acceptance:** golden fixture with Postgres → SQLite returns the right fact for now, as-of, and as-known.

### Step 6 — Conflict detection (2 h)

- `conflicts.detect(candidate, peers, predicate)`.
- Predicate registry loaded from `policies.yaml` + DB defaults.
- Normalize objects per type; half-open overlap; scope equality.
- Create `conflicts` + `conflict_members`; set members `contested`; append `CONFLICT_OPENED`.
- **Acceptance:** scenarios 2, 3, 4, 10 from `MEMORY_ARBITRATION_DESIGN.md` §11.2 pass.

### Step 7 — Arbitration (1.5 h)

- `arbitration.score(fact)` with the six features.
- `arbitrate(conflict, policy)` per §6.4.
- `resolve_conflict(conn, conflict_id, winner, method, rationale, actor)`:
  - update statuses, intervals, lineage
  - append `CONFLICT_RESOLVED` + `FACT_SUPERSEDED`/`FACT_RETRACTED`
  - update `fact_status_history`
- **Acceptance:** a high-severity human/human conflict never auto-resolves; a clear recency case does.

### Step 8 — Graph projection + export (1.5 h)

- `graph.project(conn, as_of, as_known, include_contested)` → `nx.MultiDiGraph`.
- `export.to_graph_json` with Graphify-compatible envelope and `graph.memorymesh` block.
- `export.to_facts_jsonl`.
- Atomic write; shrink guard optional but recommended.
- **Acceptance:** export validates; nodes/links counts match facts; `jq` can parse it.

### Step 9 — Query engine (2 h)

- FTS5 search over `fact_fts`.
- Entity linking from terms.
- BFS expansion over the projected graph (depth 1–3).
- Temporal/status/scope filters.
- Rank and render with fact IDs + evidence.
- **Acceptance:** "What database does orbit-api use?" returns SQLite now and PostgreSQL as-of 2025.

### Step 10 — MCP server (2 h)

- `mcp_server.py` using the official SDK, stdio transport.
- Tools: `memory_record`, `memory_query`, `memory_why`, `memory_timeline`, `memory_conflicts`, `memory_resolve`, `memory_stats`.
- Optional `project_path` argument for consistency with Graphify.
- **Acceptance:** MCP Inspector or a test client lists tools and executes a query.

### Step 11 — CLI + demo (2 h)

- `memorymesh init`, `seed`, `record`, `query`, `why`, `timeline`, `conflicts`, `resolve`, `export`, `rebuild`, `verify`, `stats`.
- `demo/seed_facts.jsonl` with the Orbit scenario.
- `demo/run_demo.py` prints a scripted narrative with Rich.
- **Acceptance:** `uv run python demo/run_demo.py` runs end-to-end without manual edits.

### Step 12 — Tests + polish (2 h)

- Unit + integration tests; aim for ≥ 80% coverage on core modules.
- `ruff check`, `mypy src`.
- Error messages are actionable.
- **Acceptance:** `uv run pytest -q` green; `uv run ruff check` clean.

### Step 13 — Submission package (1 h)

- `README.md` with quickstart, architecture diagram, demo GIF/transcript.
- `THIRD_PARTY_NOTICES.md`, `LICENSE`.
- `demo/expected_output.md` for reviewers.
- Tag the commit.

**Total:** ~20–22 hours, leaving buffer for setup issues.

---

## 7. MCP tool contracts

All tools return structured JSON (plus a human-readable text block where useful). All accept an optional `project_path`.

### 7.1 `memory_record`

```json
{
  "subject": {"label": "orbit-api", "type": "service"},
  "predicate": "uses_database",
  "object": {"label": "SQLite", "type": "technology"},
  "valid_from": "2026-03-01",
  "valid_to": null,
  "confidence": 0.94,
  "scope": {"repo": "orbit", "env": "production"},
  "evidence": [
    {
      "source_kind": "doc",
      "source_uri": "docs/adr/007-sqlite.md",
      "source_location": "L1-L20",
      "excerpt": "We migrate the primary datastore to SQLite.",
      "content": "full normalized text…",
      "trust_level": "reviewed"
    }
  ],
  "actor": "agent:codex"
}
```

Returns: `{fact_id, status, conflicts: [...], entities_created: [...]}`.

### 7.2 `memory_query`

```json
{
  "question": "What database does orbit-api use?",
  "as_of": "2025-06-01",
  "as_known": null,
  "scope": {"env": "production"},
  "include_contested": true,
  "depth": 2,
  "token_budget": 2000
}
```

Returns: `{answer, facts: [...], conflicts: [...], notes: [...]}`.

### 7.3 `memory_why`

```json
{"fact_id": "fact_..."}
```

Returns: fact, evidence, supersession chain, conflicts, event timeline, resolution rationale.

### 7.4 `memory_timeline`

```json
{"entity": "auth-service", "from": "2024-01-01", "to": null}
```

Returns: ordered versions and status transitions.

### 7.5 `memory_conflicts`

```json
{"status": "open", "severity": null, "predicate": null, "limit": 50}
```

Returns: conflict list with members, scores, and recommended action.

### 7.6 `memory_resolve`

```json
{
  "conflict_id": "cfl_...",
  "winner_fact_id": "fact_...",
  "rationale": "Reorg effective 2026-04; see #eng-org",
  "actor": "human:aayush",
  "method": "human"
}
```

Returns: resolved conflict, affected facts, events appended.

### 7.7 `memory_stats`

Returns: counts by status, open conflicts, evidence coverage, fact count, event count, schema version.

---

## 8. Demo scenario (the 3-minute pitch)

**Project:** fictional `orbit` platform.

**Seed facts:**

1. `orbit-api uses_database PostgreSQL` — valid 2024-01-15 → 2026-03-02; evidence ADR-001 + commit.
2. `orbit-api uses_database SQLite` — valid 2026-03-01 → open; evidence ADR-007 + commit.
3. `auth-service owned_by Platform` — valid 2025-11-02 → open; evidence CODEOWNERS.
4. `auth-service owned_by Identity` — valid 2026-04-10 → open; evidence org chart.
5. `orbit-api depends_on redis`, `depends_on s3` — multi-valued, no conflict.
6. `search-api uses_database Elasticsearch` — retracted in 2026.

**Script:**

```powershell
uv run memorymesh init --db data/demo.db
uv run memorymesh seed demo/seed_facts.jsonl --db data/demo.db

# Current belief
uv run memorymesh query "What database does orbit-api use?" --db data/demo.db

# History
uv run memorymesh query "What database does orbit-api use?" --as-of 2025-06-01 --db data/demo.db

# Audit trail
uv run memorymesh why fact_<postgres_id> --db data/demo.db

# Conflict: two owners, overlapping, manual policy
uv run memorymesh conflicts --db data/demo.db

# Resolution
uv run memorymesh resolve cfl_<id> --winner fact_<identity_id> ^
  --rationale "Reorg effective 2026-04; #eng-org" --actor human:aayush --db data/demo.db

# Timeline
uv run memorymesh timeline auth-service --db data/demo.db

# Rebuild + verify
uv run memorymesh rebuild --db data/demo.db
uv run memorymesh verify --db data/demo.db

# Export for the visual
uv run memorymesh export --format graph --out data/graph.json --db data/demo.db
```

**What the demo proves:**

- The same question gets a different, correct answer depending on time.
- Contradictions are detected, not averaged.
- Every answer has an evidence trail.
- History survives resolution and rebuild.
- The system is agent-accessible via MCP, not just a CLI.

---

## 9. Seed file format

`demo/seed_facts.jsonl`, one JSON object per line:

```json
{"subject":{"label":"orbit-api","type":"service"},"predicate":"uses_database","object":{"label":"PostgreSQL","type":"technology"},"valid_from":"2024-01-15","valid_to":"2026-03-02","confidence":0.92,"scope":{"repo":"orbit","env":"production"},"evidence":[{"source_kind":"doc","source_uri":"docs/adr/001-database.md","source_location":"L12-L18","excerpt":"We will use PostgreSQL 16 for the primary datastore.","content":"ADR-001 ...","trust_level":"reviewed"},{"source_kind":"commit","source_uri":"commit:9f2c4a1","source_location":null,"excerpt":"bootstrap: provision postgres primary","content":"bootstrap: provision postgres primary","trust_level":"reviewed"}]}
```

**Rules:**

- `subject` and `object` are objects with `label` + `type`; literals use `{"value": ..., "type": "..."}`.
- `valid_from` is required; `valid_to` optional.
- At least one evidence item is required for `trust_level` > `untrusted`.
- `scope` is normalized into `scope_key` (`env=production;repo=orbit`).

---

## 10. Test plan

### 10.1 Unit tests

| File | Covers |
|---|---|
| `test_ids.py` | Unicode normalization, idempotency, entity key stability, collision salting |
| `test_temporal.py` | Overlap, supersession, as-of, as-known, retraction, expiry |
| `test_conflicts.py` | Value, polarity, cardinality; guards for multi/scope/disjoint |
| `test_arbitration.py` | Scoring, margins, manual policy, human/human escalation |
| `test_provenance.py` | Evidence linking, independence, hash verification, display |
| `test_events.py` | Hash chain, tamper detection, replay |
| `test_query.py` | FTS retrieval, entity linking, temporal filters, contested labeling |
| `test_mcp.py` | Tool listing, record→query→why→resolve round trip |

### 10.2 Integration fixture

```python
def test_orbit_scenario(tmp_path):
    db = init_db(tmp_path / "test.db")
    seed(db, "demo/seed_facts.jsonl")
    assert query_current(db, "orbit-api", "uses_database") == "SQLite"
    assert query_as_of(db, "orbit-api", "uses_database", "2025-06-01") == "PostgreSQL"
    assert len(open_conflicts(db)) >= 1
    resolve(db, conflict_id, winner=identity_fact, method="human", rationale="reorg")
    assert query_current(db, "auth-service", "owned_by") == "Identity"
    assert query_as_known(db, "orbit-api", "uses_database", "2025-06-01") == "PostgreSQL"
```

### 10.3 Invariant tests

- No fact row is ever deleted.
- Sum of events for a lineage reconstructs the final state.
- `as_known` never returns a fact with `recorded_at > K`.
- A `many` predicate never creates a value conflict.
- A resolved conflict always has a non-empty rationale.
- Re-running `seed` twice yields the same fact count.

### 10.4 Manual QA checklist

- [ ] `memorymesh verify` passes after a normal demo.
- [ ] Tampering one event makes `verify` fail.
- [ ] `memory_why` shows evidence for every demo fact.
- [ ] Current query does not return a superseded fact.
- [ ] As-known query does not return future-recorded facts.
- [ ] Multi-valued dependencies show three edges, no conflict.
- [ ] Prod/staging scopes do not conflict.
- [ ] Export opens in a JSON viewer and node-link consumer.

---

## 11. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Python setup fails | Medium | High | `uv` first; `winget` fallback; Node contingency |
| Scope creep into full extraction | High | High | Freeze MVP; ingest JSONL/`graph.json`; no AST in v1 |
| Over-engineered conflict engine | Medium | Medium | Implement value/polarity/cardinality only; defer hierarchy/invariants |
| False conflicts ruin demo | Medium | High | Predicate registry with `many` for structural relations; scope keys |
| Date/time bugs | Medium | Medium | UTC ISO-8601 everywhere; golden fixtures; no local time |
| SQLite concurrency | Low | Medium | WAL; single writer; retry |
| Event replay complexity | Medium | Medium | Projections are disposable; test rebuild from day one |
| LLM cost/latency | Low | Low | Disabled by default; deterministic arbitration |
| Prompt injection via evidence | Medium | High | Treat as data; schema-validate LLM output; no tool calls from content |
| License mistakes | Low | Medium | Attribution file; permissive deps; license audit |
| Demo data looks fake | Low | Medium | Use a coherent fictional project with realistic ADRs/commits |

---

## 12. Definition of done

The prototype is done when **all** of the following are true:

- [ ] `uv run memorymesh init` creates a working DB.
- [ ] `uv run memorymesh seed demo/seed_facts.jsonl` loads the scenario idempotently.
- [ ] `query` returns the correct current fact.
- [ ] `query --as-of 2025-06-01` returns the historical fact.
- [ ] `query --as-known <date>` returns the belief at that date.
- [ ] `why` prints evidence, supersession, and conflict history.
- [ ] `conflicts` lists at least one open conflict with members and severity.
- [ ] `resolve` picks a winner, records the rationale, and preserves the loser.
- [ ] `timeline` shows the full version history.
- [ ] `rebuild` reproduces the projections; `verify` passes.
- [ ] `export` produces valid Graphify-compatible JSON.
- [ ] MCP server lists all seven tools and completes a record→query→why→resolve round trip.
- [ ] `pytest` green; core coverage ≥ 80%.
- [ ] README quickstart works from a clean checkout.
- [ ] `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md` present.
- [ ] Demo runs in under 5 minutes and tells a coherent story.

---

## 13. Stretch goals (only after done)

1. **Markdown/ADR adapter** — regex for "we use X", "migrated to Y", "deprecated"; date extraction; confidence heuristics.
2. **Graphify adapter** — read `graph.json`, map nodes/edges to entities/facts, import `also_seen` as evidence.
3. **Static graph UI** — export JSON, render with Cytoscape.js, color by status (active/contested/superseded); filter by time.
4. **Belief diff report** — `memorymesh report --since 2026-01-01` listing new facts, retractions, resolved conflicts.
5. **LLM adjudication** — Ollama with a strict JSON schema; disabled by default; audit trail.
6. **Git adapter** — commits as evidence; author authority; date from commit.
7. **Embedding search** — `sqlite-vec` or a local model for paraphrase recall.
8. **Community clustering** — NetworkX Louvain for graph view grouping.

---

## 14. Two-day schedule (if the full 48 hours is available)

| Block | Focus |
|---|---|
| **Day 1, 09:00–10:00** | Bootstrap, skeleton, DB migrations |
| **Day 1, 10:00–13:00** | Models, IDs, event log, store |
| **Day 1, 13:00–14:00** | Break |
| **Day 1, 14:00–18:00** | Temporal queries, conflict detection, arbitration |
| **Day 1, 18:00–20:00** | Graph projection, export |
| **Day 1, 20:00–22:00** | Query engine, first end-to-end test |
| **Day 2, 09:00–11:00** | MCP server |
| **Day 2, 11:00–13:00** | CLI, seed data, demo script |
| **Day 2, 13:00–14:00** | Break |
| **Day 2, 14:00–16:00** | Tests, bug fixes, polish |
| **Day 2, 16:00–18:00** | Graph UI (stretch), report |
| **Day 2, 18:00–20:00** | README, notices, rehearsal |
| **Day 2, 20:00–21:00** | Buffer |

**Freeze feature work at T-4 hours.** Rehearse the demo at least twice from a clean database.

---

## 15. Commands cheat sheet

```powershell
# Setup
uv sync --extra dev

# Database
uv run memorymesh init --db data/memory.db
uv run memorymesh seed demo/seed_facts.jsonl --db data/memory.db

# Query
uv run memorymesh query "What database does orbit-api use?" --db data/memory.db
uv run memorymesh query "..." --as-of 2025-06-01 --db data/memory.db
uv run memorymesh query "..." --as-known 2026-02-10T12:00:00Z --db data/memory.db

# Explain
uv run memorymesh why fact_... --db data/memory.db
uv run memorymesh timeline auth-service --db data/memory.db

# Conflicts
uv run memorymesh conflicts --status open --db data/memory.db
uv run memorymesh resolve cfl_... --winner fact_... --rationale "..." --actor human:aayush --db data/memory.db

# Integrity
uv run memorymesh rebuild --db data/memory.db
uv run memorymesh verify --db data/memory.db

# Export
uv run memorymesh export --format graph --out data/graph.json --db data/memory.db
uv run memorymesh export --format facts --out data/facts.jsonl --db data/memory.db

# MCP
uv run memorymesh-mcp --db data/memory.db

# Quality
uv run pytest -q
uv run ruff check src tests
uv run mypy src
```

---

## 16. Final note

The prototype does not need every feature in these documents. It needs **one coherent story**:

> "We asked a question, got a confident answer, saw the evidence, traveled back in time, found a contradiction, resolved it with a human decision, and the system remembered why."

If that works reliably, the hackathon is won. Everything else is polish.
