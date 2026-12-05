# Antigravity Handover — MemoryMesh (v2 Status)

**Project:** MemoryMesh — temporal, conflict-aware engineering knowledge memory  
**Location:** `C:\Users\Aayush\Desktop\MemoryMesh`  
**Status:** **Phase 3 readiness in progress on branch `phase-3-readiness`** — validation, packaging fix and the `SUBMISSION/` pack; not deployed (see `SUBMISSION/DEPLOYMENT.md`). `58 passed` in `pytest` on 2026-12-05. Phase 2 (brand + web app) is complete. The main UI is now the React app in `web/`, served by `src/memorymesh/api.py`; the Streamlit `app.py` is kept as a legacy UI. See section 9 for the latest state. Sections 1–8 are the earlier history and their test counts are historical.

---

## 1. Current Implementation Summary

MemoryMesh is a working, local-first engineering memory system built on SQLite (`WAL` mode, foreign keys enabled, hash-chained append-only event ledger) with a five-page dark-mode **Helvetica** Streamlit UI (`app.py`), deterministic conflict arbitration, bitemporal querying, source provenance tracking, and Graphify-compatible `graph.json` import/export.

### What is implemented

- **Core write path & outcomes (`src/memorymesh/store.py`, `src/memorymesh/__init__.py`)**:
  - Supports 6 explicit outcomes: `ADD`, `SUPERSEDE`, `COEXIST`, `CONFLICT`, `REJECT`, and `DUPLICATE`.
  - Enforces evidence presence (`REJECT` when missing/empty source URI).
  - Handles idempotent duplicate ingestion cleanly: identical claim+evidence (including previously rejected claims and non-corroborating same-value re-ingestion) returns `DUPLICATE` (`duplicate=True`) as a strict no-op without writing `ingest_results` rows or appending ledger events.
  - Enforces single canonical open conflict per `(project_id, subject_id, predicate, scope_key)` (`CONFLICT_OPENED`, `CONFLICT_EXPANDED`, `CONFLICT_MERGED`).
  - Supports human conflict resolution (`resolve_conflict`, winner becomes `confirmed`, losers retained as `retracted` history) and explicit deferral (`keep_conflict_unresolved`, logs `CONFLICT_DEFERRED` event while preserving `open` / `contested` state).
  - Closes open conflicts automatically (`CONFLICT_RESOLVED` via `recency`) if all contested claims are superseded by a later migration.
- **Append-only hash-chained ledger (`src/memorymesh/events.py`, `src/memorymesh/db.py`, `src/memorymesh/migrations/001_init.sql`)**:
  - Every state mutation appends a SHA-256 hash-chained row to `events` inside the same SQLite transaction as projections (`entities`, `entity_aliases`, `evidence`, `facts`, `fact_evidence`, `ingest_keys`, `conflicts`, `conflict_members`, `fact_status_history`, `ingest_results`, `projections_meta`).
  - `verify_chain(conn)` recomputes the entire chain and detects tampering.
- **Deterministic conflict arbitration (`src/memorymesh/arbitration.py`, `policies.yaml`, `src/memorymesh/policy.py`)**:
  - Predicate registry separates exclusive single-valued predicates (`uses_runtime`, `uses_cache`, `uses_database`, `owned_by`, `status`) from multi-valued structural predicates (`depends_on`, `deployed_on`, `has_tag`, `calls`, `imports`).
  - Scores competing claims across `authority`, `recency`, `confidence`, `corroboration`, and `specificity` and returns transparent factor explanations.
  - `auto_resolve: false` and `allow_llm: false` by default: genuine conflicts are never auto-resolved by confidence score alone.
- **Bitemporal queries & provenance (`src/memorymesh/query.py`, `src/memorymesh/clock.py`)**:
  - `current_facts()`, `as_of_facts()` (valid time: world intervals `[valid_from, valid_to)`), `as_known_facts()` (transaction time: what MemoryMesh believed at timestamp `K`, reconstructing pre-supersession `valid_to` from `FACT_ASSERTED`/`FACT_CONTESTED` events and status from `fact_status_history`), and `timeline(..., axis="valid" | "transaction")`.
  - `fact_provenance()` and `explain()` trace a fact to its original document/source, explicit `source_date` (never fabricated when absent; `None` if unrecorded), `recorded_at` (when entered MemoryMesh), `content_hash`, `actor`, `extractor`, `arbitration` decision & reason, `related_history` (including both same-lineage versions and competing conflict claims), `status_history`, and `events`.
  - `entity_provenance()` aggregates current & historical claims, deduplicated evidence, conflicts, and audit events for any entity.
  - `conflict_events()` exposes full append-only decision history for every conflict.
  - `search()` provides scope-aware, bitemporal retrieval over recorded facts with transparent scoring components.
- **Temporal Knowledge Graph & Graphify interoperability (`src/memorymesh/graph.py`, `src/memorymesh/export.py`, `src/memorymesh/graphify.py`)**:
  - `project()` supports `status_filter` (`current`, `historical`, `superseded`, `contested`, `retracted`, `all`), `as_of`, `as_known`, `env`, and `include_contested`.
  - Enriches both nodes (claims in view, evidence, date span, conflicts, full entity version history) and edges (statement, confidence, authority, valid/recorded dates, evidence, lineage history, `line_style` solid/dashed/dotted, `display_label`).
  - `export_graph_json()` / `graphify_payload()` emits a Graphify-compatible node-link envelope (`directed`, `multigraph`, `graph`, `nodes`, `links`, `hyperedges`) with `graph.memorymesh` metadata and event watermark.
  - `import_graphify()` imports Graphify `graph.json` graphs safely (`calls`/`imports`/`depends_on` remain multi-valued so structural graphs never create false value conflicts).
- **Extraction (`src/memorymesh/extract.py`)**:
  - Deterministic rule-based extractor (`extract_rule_based`) preserves explicit dates in `EvidenceIn.source_date` without fabricating missing dates; optional Gemini extraction (`extract_with_gemini`) falls back to rules if unavailable or failing.
- **Streamlit UI (`app.py`, `.streamlit/config.toml`)**:
  - Global `Helvetica, Arial, sans-serif` typography across pages, headings, buttons, inputs, tables, tooltips, and Cytoscape graph labels/popups; flat dark enterprise styling (`#0b0d11` / `#11141a` / `#151922`, `1px solid #242a35` borders, no decorative gradients, dark-themed HTML tables and contested rows, Material icon selectors preserved).
  - **Overview**: KPI metrics, grouped current beliefs with provenance tracing selector, Conflict intelligence tabs (`Open conflicts` and `Decision history & resolved`), competing-claim timelines, factor explanations, `Resolve conflict` & `Keep unresolved` controls, expandable conflict audit history, and recent activity.
  - **Ingest Knowledge**: Structured claim form (with optional explicit `source_date`), text extraction (local rules + optional Gemini), Graphify `graph.json` import, and recent ingestion log (including rejects).
  - **Knowledge Graph**: Offline Cytoscape.js embedded via `st.iframe` (with `components.html` fallback), time-context switch (`Current belief`, `As of`, `As known`), 6 knowledge status filters, environment & contested filters, distinct solid/dashed/dotted edge styling, interactive node & edge click popups, below-graph Relationship & Entity provenance inspector tabs, and in-memory Graphify `graph.json` download.
  - **Memory Timeline**: Valid-time vs. Transaction-time axis ordering, dynamic date bounds, dual time-axis cards preserving full `[valid_from -> valid_to)` and `entered MemoryMesh` timestamps, **Bitemporal snapshot** side-by-side comparator (`as_of` vs. `as_known` with preset checkpoints), and **Audit log** tab with `verify_chain()` verification.
  - **Ask Memory**: Example prompts, time-context/scope/contested controls, cited answers, expandable `Source provenance & history`, and scoring breakdown tables.
- **Demo dataset & walkthrough (`demo/seed_atlas.jsonl`, `demo/run_demo.py`, `demo/scenario.md`, `demo/graphify_sample.json`, `scripts/seed_demo.py`)**:
  - **Atlas** engineering scenario demonstrating Python 3.10 -> Python 3.12 migration (`2026-10-12` valid, `2026-10-13` recorded), legacy worker still on Python 3.10 (`COEXIST`), competing Slack claim (`CONFLICT`), Redis -> Valkey cache cutover (`2026-10-22` valid, `2026-10-23` recorded), unverified Memcached rumor (`REJECT`), explicit source dates/actors/extractors, historical queries, isolated/persisted human resolution, and clean `DUPLICATE` handling on `--no-reset`.

---

## 2. Repository Map (Actual)

```text
C:\Users\Aayush\Desktop\MemoryMesh\
├── .streamlit\config.toml          Dark theme configuration
├── app.py                          Five-page Helvetica Streamlit application
├── policies.yaml                   Predicate cardinality and arbitration policies
├── pyproject.toml                  Package metadata and dependencies
├── requirements.txt                Pip requirements (including streamlit & pytest)
├── LICENSE / LICENSE-MIT / NOTICE / THIRD_PARTY_NOTICES.md
├── assets\
│   ├── cytoscape.min.js            Bundled offline Cytoscape.js
│   └── CYTOSCAPE_LICENSE.txt
├── demo\
│   ├── seed_atlas.jsonl            7-line Atlas engineering scenario
│   ├── run_demo.py                 Terminal walkthrough (--no-reset, --resolve)
│   ├── scenario.md                 Step-by-step live demo script
│   └── graphify_sample.json        Graphify interoperability sample
├── scripts\
│   └── seed_demo.py                CLI seeder for default/custom SQLite DB
├── src\memorymesh\
│   ├── __init__.py                 Version (2.0.0), OUTCOMES, status constants
│   ├── config.py                   Paths, MEMORYMESH_DB / MEMORYMESH_PROJECT
│   ├── clock.py                    UTC timestamps, date parsing, half-open intervals
│   ├── ids.py                      Normalization (adapted from Graphify ids.py) & IDs
│   ├── models.py                   Pydantic models (CandidateFact, EvidenceIn, results)
│   ├── db.py                       SQLite WAL connection & migration runner
│   ├── migrations\001_init.sql     Core schema + ingest_results projection
│   ├── events.py                   Append-only SHA-256 hash-chained ledger
│   ├── policy.py                   policies.yaml loader
│   ├── arbitration.py              Deterministic conflict scoring & explanation
│   ├── store.py                    record_fact, resolve_conflict, keep_conflict_unresolved
│   ├── query.py                    Temporal search, provenance, entity_provenance, timeline
│   ├── graph.py                    NetworkX projection & Cytoscape JSON serialization
│   ├── export.py                   Graphify-compatible graph.json & JSONL export
│   ├── graphify.py                 Graphify graph.json import adapter
│   ├── extract.py                  Rule-based + optional Gemini claim extractor
│   └── demo_data.py                Atlas seeding & reset helpers
├── tests\
│   ├── conftest.py
│   ├── test_conflict_integrity.py  Conflict reuse, auto-close on supersession, re-conflict
│   ├── test_integration.py         Idempotent seeding, Graphify export/import, projection counts
│   ├── test_outcomes.py            ADD, SUPERSEDE, COEXIST, CONFLICT, REJECT outcomes
│   ├── test_persistence.py         Close/reconnect SQLite & chain verification
│   ├── test_provenance.py          Evidence attachment, tamper detection, conflict resolution
│   ├── test_temporal.py            Current, as-of, as-known, history, scope separation, search
│   └── test_v2_improvements.py     DUPLICATE integrity, bitemporal divergence, UI & CSS checks
└── data\                           Runtime SQLite databases & exports (gitignored)
```

---

## 3. Intentionally Deferred / Out-of-Scope Items

- **MCP server (`mcp_server.py`) & Typer CLI (`cli.py`)**: Explicitly out of scope for this phase. `pyproject.toml` lists `memorymesh.cli:main` in `[project.scripts]`, though `cli.py` is not implemented (use `scripts/seed_demo.py`, `demo/run_demo.py`, and `app.py`).
- **Automated LLM conflict adjudication**: Disabled by policy (`allow_llm: false`, `auto_resolve: false`); optional Gemini support is limited to text extraction in `extract.py` when `GEMINI_API_KEY` is set.
- **SQLite FTS5 index (`fact_fts`)**: Replaced in the active query path by tokenized lexical + entity + scope + recency scoring in `src/memorymesh/query.py` (no FTS5 table in `001_init.sql`).

---

## 4. Exact PowerShell Commands (Windows, Python 3.14.5 via `py`)

```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh

# Run the full test suite (39 tests)
py -m pytest -q

# Run the terminal walkthrough (resets data/demo_atlas.db)
py demo/run_demo.py

# Verify duplicate ingestion integrity without resetting
py demo/run_demo.py --no-reset

# Seed the default UI database (if not already seeded)
py scripts/seed_demo.py

# Launch the Streamlit UI (opens http://localhost:8501)
py -m streamlit run app.py
```

To inspect the dedicated demo database in the Streamlit UI instead of `data/memorymesh.db`:

```powershell
$env:MEMORYMESH_DB = "C:\Users\Aayush\Desktop\MemoryMesh\data\demo_atlas.db"
py -m streamlit run app.py
```

---

## 5. Verified Checks & Remaining Limitations

- **Tests**: `py -m pytest -q` -> **39 passed** (0 failures), covering all 6 outcomes (`ADD`, `SUPERSEDE`, `COEXIST`, `CONFLICT`, `REJECT`, `DUPLICATE`), bitemporal divergence (`2026-10-12` and `2026-10-22`), conflict integrity & deferral audit history, Graphify import/export, hash-chain tamper detection, persistence, `demo/run_demo.py --no-reset`, and Streamlit `AppTest` across all 5 pages.
- **Live Browser Verification**: All 5 pages verified in headless Chromium at `http://localhost:8501` with zero console/runtime errors, zero raw Material icon ligatures, dark Helvetica styling, Cytoscape node/edge click provenance popups, status filters, Bitemporal snapshot view, and Ask Memory retrieval.
- **Known Limitations**:
  - Single-process local prototype with no authentication, RBAC, or encryption at rest.
  - Rule-based extraction covers common engineering runtime/cache/database statements rather than arbitrary prose; Gemini extraction is optional and unverified with a live key.
  - Valid time is stored at day precision (`YYYY-MM-DD`); transaction time is UTC microsecond ISO-8601 (`YYYY-MM-DDTHH:MM:SS.ffffffZ`).
  - `pyproject.toml` retains `[project.scripts] memorymesh = "memorymesh.cli:main"` as a placeholder; use `scripts/seed_demo.py` and `demo/run_demo.py` directly.

---

## 6. Design Fine-Tuning, Obsidian Graph & GitHub Repository Stress-Test Update

### Changes Made

1. **Bundled Helvetica Font Family (`helvetica-255/` -> `app.py`)**
   - Added cached `@font-face` embedding (`helvetica_font_faces_css()`) loading `Helvetica.ttf` (400), `Helvetica-Bold.ttf` (700), `helvetica-light-587ebe5a59211.ttf` (300), `Helvetica-Oblique.ttf` (400 italic), and `Helvetica-BoldOblique.ttf` (700 italic) as `'MemoryMeshHelvetica'` across both the main Streamlit DOM and the sandboxed Cytoscape `st.iframe`, while preserving Material icon font selectors.

2. **Replaced All Purple with Bright Pink (`app.py`, `src/memorymesh/graph.py`, `.streamlit/config.toml`)**
   - Removed every purple/violet token (`#a371f7`, `--violet`) across Python, CSS, and graph palettes.
   - Applied bright pink (`#ff4da6` / `#ff6ec7` / `#ffb3da`) across Streamlit `primaryColor`, brand mark, status/outcome badges (`SUPERSEDE`, `asserted`), primary buttons, active tabs, timeline rail/dots, and graph `service` / `concept` nodes.

3. **Smooth Motion & Subtle Blurry-Edge UI Polish (`app.py`)**
   - Added a non-blocking optical blurry-edge viewport frame (`.mm-edge-frame`, `.mm-edge-top`, `.mm-edge-bottom`, `.mm-edge-left`, `.mm-edge-right`) and frosted-glass (`backdrop-filter: blur(...)`) cards, hero header, sidebar, and popovers.
   - Added GPU-friendly entrance and interaction transitions (`transform` and `opacity` with `cubic-bezier(0.23, 1, 0.32, 1)`, button `:active` press scale, pointer-gated `:hover` lift, and `prefers-reduced-motion` fallback).

4. **Obsidian-Style Interactive Knowledge Graph (`app.py`, `src/memorymesh/graph.py`)**
   - Redesigned the Cytoscape canvas with a dark constellation dot-grid, soft edge-blur vignette, circular nodes with luminous halos sized by claim count, hidden-at-rest edge labels (revealed on hover or via the `Labels` toggle), and sleek dark scrollbars.
   - Added Obsidian neighbor focus (hovering a node highlights its connected neighborhood and dims unrelated nodes/edges) plus a floating frosted toolbar (`Filter graph nodes...`, `Fit`, `Re-layout`, `Labels`) and slide-in provenance inspector (`#info`).

5. **Real-World GitHub Repository Stress Suite & Core Fixes (`scripts/stress_test_github_repos.py`, `tests/test_github_repo_pipeline.py`, `src/memorymesh/extract.py`, `src/memorymesh/query.py`)**
   - Created `scripts/stress_test_github_repos.py` to clone real GitHub repositories into a temporary directory (leaving `data/memorymesh.db` untouched), extract AST `imports`/`calls` graphs into Graphify format, parse `pyproject.toml` / `setup.cfg` / `setup.py` metadata and git commit provenance, and exercise all 6 outcomes (`ADD`, `SUPERSEDE`, `COEXIST`, `CONFLICT`, `REJECT`, `DUPLICATE`), bitemporal queries, conflict deferral & human resolution, Graphify round-trip export, and SHA-256 hash-chain verification.
   - Fixed two real-repo edge cases uncovered during stress testing:
     - `src/memorymesh/extract.py`: generalized rule-based subject matching beyond hardcoded demo names to arbitrary repository/service names, kept inline `. Source: ...` clauses attached to their sentence, and preserved file extensions (`.md`, `.toml`, etc.) in extracted source URIs.
     - `src/memorymesh/query.py`: matched subject/entity filters against normalized labels (`se.norm_label`) in `list_facts`, `as_of_facts`, `as_known_facts`, and `timeline` so hyphen/underscore package variants (`sample-pkg` vs `sample_pkg`) resolve consistently.

### Live GitHub Repository Stress-Test Results

Executed via `py scripts/stress_test_github_repos.py` (all 5 repositories passed with `chain_verified = True`):

| Repository | Head Commit | AST Nodes / Links | Duplicate Re-import | Active / Hist. Facts | Ledger Events | Hash Chain |
| --- | --- | --- | --- | --- | --- | --- |
| `pallets/itsdangerous` | `672971d66a2e` | 60 / 45 | 45 skipped (0 writes) | 33 / 2 | 91 | Verified |
| `jpadilla/pyjwt` | `0d231bfe088f` | 110 / 45 | 45 skipped (0 writes) | 48 / 2 | 105 | Verified |
| `encode/httpx` | `e347fb5e93b9` | 245 / 45 | 45 skipped (0 writes) | 51 / 2 | 111 | Verified |
| `keleshev/schema` | `310a1239b62f` | 188 / 45 | 45 skipped (0 writes) | 46 / 2 | 114 | Verified |
| `python-attrs/attrs` | `024bf0140284` | 263 / 45 | 45 skipped (0 writes) | 45 / 2 | 118 | Verified |

- **Automated Test Suite**: `py -m pytest -q` -> **41 passed** (including `tests/test_github_repo_pipeline.py` and updated UI/CSS assertions in `tests/test_v2_improvements.py`).
- **GitHub Stress Command**: `py scripts/stress_test_github_repos.py`

---

## 7. Impeccable (`v4.13.2`) + Taste (`2.5.1`) Audit & Polish Pass

Ran live desktop (`1440x900`) and mobile (`390x844`) visual captures (`impeccable shot http://localhost:8501`) and DOM quality detection (`impeccable detect --json http://localhost:8501`), resolving all **67 hydrated DOM warnings down to `0` (`[]`)**:

- **Typography & Legibility Floor (`0` `undersized-ui-text` / `0` `tiny-text`)**: Raised all micro-badges, scope pills, table headers, timestamps, and metadata rows to `>= 12px`, and capped prose measure at `66–72ch` (`0` `line-length` hits).
- **WCAG AA Contrast (`0` `low-contrast`)**: Added explicit `"open"` / `"resolved"` status colors, raised badge fallback and secondary `--dim` text tokens (`#a6b0c3` / `#8f99ae`, >= 5.6:1 contrast on dark surfaces).
- **Mobile & Touch Responsiveness (`390x844`)**: Changed `initial_sidebar_state` to `"auto"` so mobile screens collapse the sidebar cleanly instead of overlapping content, added `@media (max-width: 768px)` single-column rules (including mobile bottom-sheet `#info` in the graph iframe), and enforced `44px` coarse-pointer tap targets.
- **Craft Floor & Browser Surfaces (`0` `dark-glow`)**: Replaced one-sided left card stripes (`border-left: 4px`) with full tinted borders, swapped Unicode `[!]` / `◈` glyphs for crisp inline SVGs, replaced colored button glows with grounded dark elevation shadows, and themed `::selection`, `caret-color`, `:focus-visible`, and `tabular-nums`.

---

## 8. Phase 1: Repository Intelligence Engine (Milestone Progress)

### Milestone 1 — Completed (`Schema v2`, Batched Store & Subgraph Projection)
- **Completed:**
  - Added [`src/memorymesh/migrations/002_repo_intelligence.sql`](src/memorymesh/migrations/002_repo_intelligence.sql) (`repositories`, `repo_snapshots`, `repo_file_cache`, `code_chunks`, `code_chunks_fts` FTS5, `chunk_embeddings`) and bumped `SCHEMA_VERSION = 2` in [`src/memorymesh/db.py`](src/memorymesh/db.py).
  - Registered repository predicates (`contains`, `defines`, `imports`, `calls`, `inherits`, `implements`, `configured_by`, `documented_by`, `tested_by`, `modified_by`) in `policies.yaml` and `policy.py`.
  - Added `STRUCTURAL_ENTITY_TYPES` exact lookup (skipping fuzzy merges for code symbols/files), high-throughput `record_facts_batch()`, and `expire_facts()` in [`src/memorymesh/store.py`](src/memorymesh/store.py), plus fast `prev_hash` chaining in `events.py`.
  - Extended `NODE_COLORS`, `GRAPHIFY_FILE_TYPES`, `source_location` preservation (`export.py`), and SQL-bounded lazy `project_subgraph()` (`graph.py`).
- **Tests:** `py -m pytest tests/test_milestone1_schema_batch.py -q` -> **2 passed** (3,000-fact batch ingest + duplicate idempotency + `verify_chain()` + lazy subgraph + expiry in <2s).
- **Next:** Milestone 2 — GitHub & local git connector, preprocessor, Python/JS/TS/Go/Java structural parsers, and docs/config analyzers.

### Milestone 2 — Completed (GitHub Connector, Preprocessor & Multi-Language Analyzers)
- **Completed:**
  - Implemented [`src/memorymesh/repo/git_connector.py`](src/memorymesh/repo/git_connector.py): URL/path validation, `redact_secrets()`, GitHub REST metadata + branch fetcher with rate-limit/retry handling and `git ls-remote` fallback, branch/commit checkout (`GIT_SSL_CAINFO` OpenSSL backend support on Windows, token via `http.extraHeader` only), commit history, and `diff_commits()`.
  - Implemented [`src/memorymesh/repo/preprocess.py`](src/memorymesh/repo/preprocess.py): `.gitignore` filtering, binary detection, `.git`/`node_modules`/cache/lockfile exclusions, monorepo package detection, size/count limits (`max_files`, `max_file_bytes`), and per-reason skip tracking.
  - Implemented pluggable structural parsers under [`src/memorymesh/repo/parsers/`](src/memorymesh/repo/parsers/base.py) for Python (`ast`), JavaScript/TypeScript, Go, and Java extracting symbols, `IMPORTS`, `DEFINES`, `CALLS`, `INHERITS`, `IMPLEMENTS`, `TESTED_BY`, API endpoints, env configs, and `EXTRACTED` vs `INFERRED` provenance tiers.
  - Implemented [`src/memorymesh/repo/docs_config.py`](src/memorymesh/repo/docs_config.py) analyzing manifests (`pyproject.toml`, `requirements*.txt`, `package.json`, `go.mod`, `Cargo.toml`, `pom.xml`), Docker/CI/env/OpenAPI configs, and heading-chunked Markdown docs (`DOCUMENTED_BY` only, never `CALLS`).
- **Tests:** `py -m pytest tests/test_milestone2_parsers_and_git.py -q` -> **4 passed**.
- **Next:** Milestone 3 — Incremental/temporal repository ingestor, provider-independent AI + embeddings (`ai.py`), and hybrid retrieval / impact / commit comparison (`repo_query.py`).

### Milestone 3 — Completed (Incremental Temporal Ingestor, Hybrid Retrieval & AI)
- **Completed:**
  - Implemented [`src/memorymesh/repo/ingestor.py`](src/memorymesh/repo/ingestor.py): snapshot checkpointing (`repo_snapshots`), content-hash caching (`repo_file_cache`) skipping unchanged files in 0 writes, `expire_facts()` on modified/deleted files (fixing `ingest_keys` cleanup on expiry so unchanged lines re-assert cleanly across same-day commits), parallel `ThreadPoolExecutor` parsing + batched SQLite writes, `code_chunks`/`code_chunks_fts` + `chunk_embeddings` indexing, and memory/duration/provenance instrumentation.
  - Implemented [`src/memorymesh/ai.py`](src/memorymesh/ai.py): `LocalHashEmbeddingProvider`, `GeminiEmbeddingProvider`, `DeterministicAIProvider`, and `GeminiAIProvider` (`GEMINI_API_KEY` / `GEMINI_MODEL`, bounded context, cache, retry/backoff, and automatic fallback to offline deterministic synthesis).
  - Implemented [`src/memorymesh/repo_query.py`](src/memorymesh/repo_query.py): `ask_repository()` (hybrid FTS5 + vector cosine + structural graph traversal + bitemporal filtering + explicit insufficient-evidence refusal), `analyze_impact()`, `list_repo_snapshots()`, and `compare_snapshots()`.
- **Tests:** `py -m pytest tests/test_milestone3_ingest_retrieval_ai.py -q` -> **2 passed**.
- **Next:** Milestone 4 — Integrate `Repository Intelligence` page & lazy subgraph projection into `app.py` (preserving existing Atlas screens).

### Milestone 4 — Completed (`Repository Intelligence` Streamlit Integration)
- **Completed:**
  - Updated [`app.py`](app.py) to add a sidebar `Active workspace project` switcher (defaulting to `"atlas"` so Atlas workflows stay unchanged), switch `Knowledge Graph` to bounded lazy `project_subgraph()` (`max_nodes=180, max_edges=320`) with truncation notice, and add the `Repository Intelligence` page (`Ingest Repository`, `Codebase Explorer & Graph`, `Ask Repository`, `Impact Analysis`, `Commit Comparison & History`).
  - Updated [`tests/test_v2_improvements.py`](tests/test_v2_improvements.py) to verify all 6 Streamlit pages cleanly.
- **Tests:** `py -m pytest -q` -> **49 passed** (0 failures).
- **Next:** Milestone 5 — Benchmark Django, VS Code, LangChain, PyTorch, and Kubernetes, verify CLI + live server, and update documentation.

### Milestone 5 — Completed (5-Repository Benchmarks, Performance Tuning, Backend Report & Final Verification)
- **Completed:**
  - **Batch & Ingestion Performance Tuning:** Hoisted per-project SQLite cache lookups outside the chunk loop in [`src/memorymesh/store.py`](src/memorymesh/store.py) (`record_facts_batch`), added 27-char UTC ISO fast-path in [`src/memorymesh/clock.py`](src/memorymesh/clock.py), added token hash memoization in [`src/memorymesh/ai.py`](src/memorymesh/ai.py), enabled `PRAGMA synchronous=NORMAL` alongside WAL in [`src/memorymesh/db.py`](src/memorymesh/db.py), tuned `batch_size=8000` in [`src/memorymesh/repo/ingestor.py`](src/memorymesh/repo/ingestor.py), and enabled `--filter=blob:limit=... --single-branch` partial shallow clones in [`src/memorymesh/repo/git_connector.py`](src/memorymesh/repo/git_connector.py).
  - **Authentic 5-Repository Benchmarks (`scripts/benchmark_phase1_repos.py` -> [`data/phase1_benchmarks.json`](data/phase1_benchmarks.json)):**
    Every repository hit `100.0%` provenance coverage, `0` parse errors, `chain_verified = True`, non-empty hybrid Q&A & impact graphs, and `reingest_facts_written = 0` (`1,000` unchanged cached files skipped). Each run was explicitly bounded at `max_files=1000` (honestly reported as `status="partial"`).

    | Repository | Commit SHA | Discovered / Processed | Symbols / Relations | Nodes / Active Edges | Duration / Peak Mem | Provenance / Chain |
    | --- | --- | --- | --- | --- | --- | --- |
    | `django/django` | `6627fe5101` | `6,947` / `1,000` | `17,588` / `71,662` | `30,054` / `72,500` | `87.39s` / `338.28 MB` | `100.0%` / Verified |
    | `microsoft/vscode` | `21d1e49b04` | `20,590` / `1,000` | `11,104` / `39,133` | `20,139` / `39,717` | `84.32s` / `193.62 MB` | `100.0%` / Verified |
    | `langchain-ai/langchain` | `92755211c7` | `3,250` / `1,000` | `4,908` / `18,514` | `8,599` / `19,328` | `33.22s` / `98.83 MB` | `100.0%` / Verified |
    | `pytorch/pytorch` | `686f3bdf7f` | `22,060` / `1,000` | `16,397` / `67,875` | `30,654` / `68,062` | `158.38s` / `334.26 MB` | `100.0%` / Verified |
    | `kubernetes/kubernetes` | `2e9613925f` | `15,110` / `1,000` | `7,072` / `32,406` | `12,690` / `33,316` | `71.49s` / `157.37 MB` | `100.0%` / Verified |

  - **Backend Documentation & Flow Diagrams:** Generated [`BACKEND_ARCHITECTURE_AND_WORKFLOW.docx`](BACKEND_ARCHITECTURE_AND_WORKFLOW.docx) (plus PNG flow diagrams in `docs/diagrams/`) via [`scripts/generate_backend_doc.py`](scripts/generate_backend_doc.py) and companion Markdown report [`BACKEND_ARCHITECTURE_AND_WORKFLOW.md`](BACKEND_ARCHITECTURE_AND_WORKFLOW.md).
- **Verification:**
  - `py -m pytest -q` -> **49 passed** (0 failures).
  - `py demo/run_demo.py` & `py demo/run_demo.py --no-reset` -> passed cleanly with `Hash chain verified: True` and `{'DUPLICATE': 7}` zero-write idempotency.
  - Streamlit server restarted on `http://localhost:8501`.
- **Known Limitations:**
  - `GEMINI_API_KEY` is unset locally; Gemini API paths & backoff fallback were verified via mocked unit tests (`tests/test_milestone3_ingest_retrieval_ai.py`), while live runs use offline deterministic synthesis + `LocalHashEmbeddingProvider`.
  - Windows Application Control (`WDAC`) blocks unsigned native C extensions (`tree-sitter-language-pack`), so JS/TS, Go, and Java use pure-Python structural lexical parsers while Python uses stdlib `ast`.
  - Large benchmark runs were intentionally bounded to `max_files=1000` and recorded honestly as `partial`.

---

## 9. Phase 2 — Product Design, Brand Identity & Web App (Completed, awaiting Phase 3 approval)

### What changed
- **Positioning and voice:** "Understand any codebase. Remember why it works." Full audit, messaging pillars, voice and tone rules, terminology and the design system live in [`docs/PHASE2_BRAND_AND_DESIGN.md`](docs/PHASE2_BRAND_AND_DESIGN.md). Built with the Taste (`high-end-visual-design`, `design-taste-frontend`) and Marketing `brand-review` skills; the deliberate conflicts between them and the brief (Helvetica kept, small radii, violet used only for transaction time) are recorded there.
- **Visual direction:** light, Flourish-inspired editorial UI: white paper, black app frame, Helvetica (bundled `helvetica-255/`, served at `/fonts`, Arial/sans-serif fallback), one blue accent. Colour carries meaning: blue = current / valid time, violet = recorded / transaction time, amber = contested, grey = history, red = rejected. This reverses the Section 6 "pink, no violet" Streamlit palette for the web app only; `app.py` is untouched.
- **New JSON API (`src/memorymesh/api.py`, Starlette + uvicorn):** wraps the existing backend functions without changing them. It adds read endpoints for workspaces, facts, provenance, timeline, snapshot, events, conflicts, graph (bounded, time-aware, filterable) and graph export. It also covers ask, impact, snapshots and compare, and the repository explorer (`/repo/files`, `/repo/source`, `/repo/search`). Write endpoints cover conflicts (resolve/defer), claims, extract, Graphify import and demo seeding. Repository metadata and ingestion run as background jobs (`/repo/ingest`, `/jobs/{id}`; one at a time, token kept in memory only). It also hosts the built SPA.
- **Web app (`web/`, React 18 + TypeScript + Vite + Cytoscape, no router or UI-kit dependency):** homepage plus seven workspace screens (Overview, Add to memory, Explorer, Graph, Ask, Memory, Conflicts). The route table is in the README.
- **Backend, database, arbitration and ingestion are unchanged.** No migrations.
- **Tests:** added `tests/test_api.py` (6 tests). Total **55 passed**.
- **Packaging:** `starlette` and `uvicorn` added to `requirements.txt` / `pyproject.toml`; `memorymesh-web` script; `web/node_modules/` and `web/dist/` gitignored. `web/package.json` overrides `rollup` with `@rollup/wasm-node` because Windows Application Control blocks Rollup's native `.node` binary (same WDAC issue as `tree-sitter`).

### Run
```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh
py -m pip install -r requirements.txt
cd web; npm install; npm run build; cd ..
$env:PYTHONPATH = "src"
py -m memorymesh.api          # http://127.0.0.1:8000
py -m pytest -q               # 55 passed
```

### Verified by hand (built-in browser, 1440px and 390px)
Using a copy of the DB with Atlas, `pallets/itsdangerous` and `encode/starlette` (7,868 facts):
- homepage
- repository lookup, mapping with live stages, and the incremental summary
- graph focus search, hops, inspector, source drawer, and 600 of 2,505 nodes rendered
- Explorer code search and source jump
- Ask question, impact (`Signer`) and compare
- Memory snapshot and audit log
- a sourceless claim rejected
- an Atlas conflict kept open, then resolved, with the ledger still verified.

Three bugs were found and fixed during testing:
- `SourceRef` used the reserved `ref` prop.
- Job polling looped when the workspace refreshed.
- The number input `step`s rejected the defaults.

The topbar also overflowed at 390px; that's fixed too.

### Known limitations
- The API has no auth; it binds to 127.0.0.1. Jobs are in-memory only.
- The JS bundle is one ~740 KB chunk, mostly Cytoscape.
- The source viewer shows only indexed lines.
- There are no frontend unit tests; the UI was tested by hand.
- Repository answers without Gemini are assembled deterministically by the existing `ask_repository` and can be list-like; answer quality is a backend concern for Phase 3.
- The homepage conflict illustration uses the Atlas seed's real scores (0.86 / 0.56) as static values.

### Next
Phase 3 has **not** been started and needs explicit approval.
