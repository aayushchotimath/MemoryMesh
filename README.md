<p align="center">
  <img src="docs/media/poster.svg" width="100%" alt="MemoryMesh: long-term AI memory that knows what changed, when it changed and who said so. SNH'26, AI track, problem SNH-AI-03.">
</p>

<p align="center">
  <a href="https://memorymesh-demo.onrender.com"><img alt="Live demo: read-only" src="https://img.shields.io/badge/live%20demo-read--only-34C759?style=for-the-badge"></a>
  <a href="docs/media/walkthrough.mp4"><img alt="Walkthrough video, 3:41" src="https://img.shields.io/badge/walkthrough-3%3A41-AF52DE?style=for-the-badge"></a>
  <img alt="85 tests passing" src="https://img.shields.io/badge/tests-85%20passing-007AFF?style=for-the-badge">
  <a href="LICENSE"><img alt="Licence: Apache-2.0" src="https://img.shields.io/badge/licence-Apache--2.0-FF9500?style=for-the-badge"></a>
</p>

<h3 align="center">Understand any codebase. Remember why it works.</h3>

MemoryMesh turns complex software repositories into living knowledge graphs,
connecting code, architecture, decisions and changes over time. It remembers
what a team believed, when it was true, why it changed, and which source said so.

It runs locally: one SQLite file, a hash-chained event ledger, deterministic
conflict arbitration, bitemporal queries, Graphify-compatible `graph.json`
import/export, and a React web app (`web/`) served by a small JSON API
(`src/memorymesh/api.py`). The original Streamlit UI (`app.py`) still works.

## 🎬 Walkthrough

<p align="center">
  <a href="docs/media/walkthrough.mp4"><img src="docs/media/teaser.gif" width="100%" alt="Short preview: the Atlas graph rewinding in time, a conflict scored 0.86 vs 0.56, and the graph of this repository"></a>
</p>
<p align="center">
  <a href="docs/media/walkthrough.mp4"><b>▶ Watch the full narrated walkthrough</b></a> · 3:41 · subtitled
</p>

## ✨ How it works

```mermaid
flowchart LR
    S["📄 Sources<br/>docs, chats, code, Graphify"] --> R["🔎 Read<br/>parsers + rule-based extraction"]
    R --> D{"⚖️ Decide<br/>add · replace · keep both<br/>conflict · reject · skip"}
    D --> M[("🧠 Remember<br/>facts with 2 dates<br/>hash-chained ledger")]
    M --> A["💬 Serve<br/>graph · ask · timeline · conflicts"]
    D -. sources disagree .-> P(["🙋 A person decides"])
    P -.-> M
    classDef s fill:#FDEBDD,stroke:#F2762E,color:#1C1C1E
    classDef r fill:#FBE3EF,stroke:#E0569B,color:#1C1C1E
    classDef d fill:#EEE5FA,stroke:#8E5BD6,color:#1C1C1E
    classDef m fill:#E2EBFD,stroke:#2F6BEA,color:#1C1C1E
    classDef a fill:#DFF3E9,stroke:#2E9F6B,color:#1C1C1E
    class S s
    class R r
    class D,P d
    class M m
    class A a
```

## 📸 Snapshots

<p align="center"><img src="docs/media/home.png" width="100%" alt="MemoryMesh landing page"><br/><sub>Paste a repository, get a memory graph that remembers why</sub></p>

<table>
  <tr>
    <td width="50%"><img src="docs/media/graph.png" alt="Atlas knowledge graph"><br/><sub><b>Graph</b> · solid is current, dashed is contested, dotted is history</sub></td>
    <td width="50%"><img src="docs/media/memory-timeline.png" alt="Memory page comparing what was true with what was known"><br/><sub><b>Memory</b> · what was true vs what the team knew, on any date</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/ask-with-sources.png" alt="Ask page answering with cited sources"><br/><sub><b>Ask</b> · every answer cites its sources and flags disagreement</sub></td>
    <td><img src="docs/media/conflict-scoring.png" alt="Conflict between two claims with factor scores"><br/><sub><b>Conflicts</b> · both claims kept, scored 0.86 vs 0.56, a person decides</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/repo-mapping.png" alt="Mapping this repository"><br/><sub><b>Map a repo</b> · unchanged files are skipped, so re-mapping took 2.2 s</sub></td>
    <td><img src="docs/media/repo-overview.png" alt="Repository overview"><br/><sub><b>Overview</b> · 117 files and 3,755 facts, every one with a source</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/repo-graph.png" alt="Graph of this repository"><br/><sub><b>Code graph</b> · 1,466 modules, classes and functions</sub></td>
    <td><img src="docs/media/repo-ask.png" alt="Asking where the public API is defined"><br/><sub><b>Ask about code</b> · answers cite file and line</sub></td>
  </tr>
</table>

---

The bundled fictional project is **Atlas**. It demonstrates all six ingestion
outcomes:

| Outcome | Meaning | Atlas example |
|---|---|---|
| `ADD` | New fact (or new corroborating evidence); nothing overlaps it. | Production cache uses Redis. |
| `SUPERSEDE` | A genuine change replaces an older value; the old fact is preserved as historical. | Python 3.10 → 3.12; Redis → Valkey. |
| `COEXIST` | Different subject, scope, or multi-valued predicate; both facts remain active. | Legacy worker uses Python 3.10 while the backend uses 3.12. |
| `CONFLICT` | Same subject, predicate, and scope disagree; both claims are preserved and marked contested. | A teammate claims production still runs Python 3.10. |
| `REJECT` | Unsupported claim; no evidence, no fact. | An unverified rumor about Memcached. |
| `DUPLICATE` | Exact re-ingestion of already recorded evidence (or already rejected claim); strict no-op with no audit noise. | Re-running `demo/run_demo.py --no-reset`. |

Nothing is silently overwritten: superseded, retracted, and rejected material
stays in the ledger and remains inspectable.

**Submission pack:** [`SUBMISSION/`](SUBMISSION/) — project summary, demo script,
test results, deployment status and AI disclosure. Live demo (read-only): <https://memorymesh-demo.onrender.com> ·
Video: [`docs/media/walkthrough.mp4`](docs/media/walkthrough.mp4). The full app is local-only. The public demo runs in a
separate **read-only demo mode** (`MEMORYMESH_DEMO_MODE=read_only`) with fresh
Atlas data, and the API refuses every write. It is configured for Render's free
plan in `render.yaml`, which means cold starts after 15 idle minutes and data
reset on every restart. See [`SUBMISSION/DEPLOYMENT.md`](SUBMISSION/DEPLOYMENT.md).

---

## Quickstart

Tested on Windows with Python 3.14.5 (`py`). Requires Python 3.11 or newer.

```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh

# Install dependencies (skip if already installed)
py -m pip install -r requirements.txt

# Run the automated test suite (85 tests)
py -m pytest -q

# Seed the Atlas scenario into data/memorymesh.db (omit --reset to keep existing data)
py scripts/seed_demo.py --reset

# Build the web app once (Node 20+; needs ~1 minute the first time)
cd web
npm install
npm run build
cd ..

# Start the web app and API on http://127.0.0.1:8000
$env:PYTHONPATH = "src"
py -m memorymesh.api

# Optional: the legacy Streamlit UI on http://localhost:8501
py -m streamlit run app.py

# Optional: reproduce the Phase 1 5-repository benchmark into data/phase1_benchmarks.json
py -u scripts/benchmark_phase1_repos.py
```

Open <http://127.0.0.1:8000> for the homepage and <http://127.0.0.1:8000/app>
for the workspace. The homepage can seed Atlas for you if it's missing.

For frontend work with hot reload, run the API as above, then in a second
terminal `cd web; npm run dev` and open <http://localhost:5173> (Vite proxies
`/api` and `/fonts` to the API; set `MEMORYMESH_API` to point it elsewhere).

On Windows machines with Smart App Control, Rollup's native binary is blocked;
`web/package.json` therefore overrides `rollup` with `@rollup/wasm-node`, which
needs no native code.

### Terminal walkthrough & duplicate integrity check

```powershell
# Reset data/demo_atlas.db and run the full Atlas narrative
py demo/run_demo.py

# Re-run against the same DB to verify explicit DUPLICATE no-op handling
py demo/run_demo.py --no-reset

# Optional: persist the human conflict resolution step in demo_atlas.db
py demo/run_demo.py --no-reset --resolve
```

`demo/run_demo.py` resets `data/demo_atlas.db` by default, seeds Atlas, prints
outcomes and provenance, evaluates valid-time and transaction-time divergence,
shows the open conflict and deterministic recommendation, demonstrates human
conflict resolution (in an isolated copy unless `--resolve` is passed), verifies
the hash chain, and exports `data/demo_graph.json`. Re-running with `--no-reset`
reports `{'DUPLICATE': 7}` with `Persisted writes: {}` and zero added audit
events. It never calls a paid API.

### Use the demo database in the UI

```powershell
$env:MEMORYMESH_DB = "C:\Users\Aayush\Desktop\MemoryMesh\data\demo_atlas.db"
py -m streamlit run app.py
```

### Optional: Gemini & GitHub API environment variables

Rule-based claim extraction and local offline repository indexing (`LocalHashEmbeddingProvider` + `DeterministicAIProvider`) are active by default with **zero paid APIs required**.

- **Gemini (`GEMINI_API_KEY` / `GEMINI_MODEL`):** Enables optional Gemini prose extraction, repository Q&A synthesis and embeddings, with retries and automatic offline fallback. Without `GEMINI_MODEL`, Q&A defaults to `gemini-2.5-flash` and extraction to `gemini-1.5-flash`; embeddings use `text-embedding-004`. These paths have not been run against a live key, so set `GEMINI_MODEL` explicitly. See [`SUBMISSION/AI_DISCLOSURE.md`](SUBMISSION/AI_DISCLOSURE.md).
- **GitHub (`GITHUB_TOKEN`):** Optional personal access token for private repositories or higher GitHub REST API rate limits; public GitHub URLs clone without authentication. Tokens are scrubbed by `redact_secrets()` and passed to git only via `http.extraHeader`.

```powershell
$env:GEMINI_API_KEY = "..."
$env:GEMINI_MODEL = "gemini-1.5-flash"   # optional
$env:GITHUB_TOKEN = "ghp_..."            # optional, for private GitHub repos
$env:PYTHONPATH = "src"
py -m memorymesh.api
```

No live external LLM API key is required for any automated test or benchmark.

---

## The Atlas scenario

Seed file: `demo/seed_atlas.jsonl` (6 valid claims + 1 rejected claim).

| Valid date | Entered MemoryMesh | Claim | Outcome |
|---|---|---|---|
| 2026-10-01 | 2026-10-01 09:00 UTC | Production backend uses Python 3.10 (`ADR-001`, source date `2026-09-28`). | `ADD` |
| 2026-10-12 | 2026-10-13 09:30 UTC | Production backend migrated to Python 3.12 (`ADR-012`, source date `2026-10-12`). | `SUPERSEDE` |
| 2026-10-15 | 2026-10-15 10:15 UTC | Legacy worker still requires Python 3.10 (`docs/legacy-worker.md`, source date `2026-10-14`). | `COEXIST` |
| 2026-10-18 | 2026-10-18 16:45 UTC | A teammate claims production still uses Python 3.10 (Slack thread, untrusted). | `CONFLICT` |
| 2026-10-20 | 2026-10-20 08:20 UTC | Production cache uses Redis (`ADR-020`, source date `2026-10-19`). | `ADD` |
| 2026-10-22 | 2026-10-23 08:45 UTC | Production cache replaced Redis with Valkey (`ADR-022`, source date `2026-10-22`). | `SUPERSEDE` |
| 2026-10-23 | 2026-10-23 12:00 UTC | Unverified rumor: production cache uses Memcached (no evidence). | `REJECT` |

Fresh seed result:

```text
{'ADD': 2, 'SUPERSEDE': 2, 'COEXIST': 1, 'CONFLICT': 1, 'REJECT': 1}
```

Re-seeding the same database (`--no-reset`):

```text
{'DUPLICATE': 7}  (Persisted writes: {}, 0 new ledger events)
```

After fresh seeding, the projection contains 6 facts (4 current, 2 historical),
7 entities, 6 evidence records, 1 open conflict, and 18 ledger events.

**Current belief**

- `backend` uses runtime **Python 3.12** — contested (valid from `2026-10-12`, entered `2026-10-13`)
- `backend` uses runtime **Python 3.10** — contested (Slack claim from `2026-10-18`)
- `legacy-worker` uses runtime **Python 3.10** — asserted
- `cache` uses cache **Valkey** — asserted (valid from `2026-10-22`, entered `2026-10-23`)

**Historical facts preserved**

- `backend` Python 3.10, valid `2026-10-01` → `2026-10-12` (`superseded`)
- `cache` Redis, valid `2026-10-20` → `2026-10-22` (`superseded`)

**Deterministic conflict recommendation:** Python 3.12 (`score 0.859` vs `0.561`,
margin `0.298`, as printed by `demo/run_demo.py` on 2026-12-05; the recency factor
depends on the current date, so exact scores can drift slightly), with factor explanation citing higher authority (`0.90` vs
`0.35`) and confidence (`0.95` vs `0.55`). Genuine conflicts are never
auto-resolved on score alone; an operator resolves or defers (`Keep unresolved`)
in the UI.

**Bitemporal checkpoints**

| Query | Axis | Result |
|---|---|---|
| `as_of 2026-10-05` | Valid time | `backend` Python 3.10 (the fact valid then; now `superseded`) |
| `as_of 2026-10-12` | Valid time | `backend` Python 3.12 (migration cutover date in the real world) |
| `as_known 2026-10-12` | Transaction time | `backend` Python 3.10 (`ADR-012` had not entered MemoryMesh until `2026-10-13`) |
| `as_of 2026-10-16` | Valid time | `backend` Python 3.12 + `legacy-worker` Python 3.10 |
| `as_known 2026-10-20` | Transaction time | `backend` Python 3.12, `legacy-worker` Python 3.10, contested `backend` 3.10, **Redis** |
| `as_of 2026-10-22` | Valid time | Includes `cache` **Valkey** (cutover effective `2026-10-22`) |
| `as_known 2026-10-22` | Transaction time | Still `cache` **Redis** (`ADR-022` was entered on `2026-10-23`) |

A step-by-step walkthrough is in [`demo/scenario.md`](demo/scenario.md).

---

## The web app

The Phase 2 web app replaces the Streamlit UI as the main interface. Its design
tokens and components live in `web/src/styles.css`.

| Route | Screen | What it does |
|---|---|---|
| `/` | Homepage | Positioning, a live Atlas graph with Today / True on 5 Oct / Known on 22 Oct, search vs MemoryMesh, the four-step pipeline, features, repositories on this machine, and a GitHub link field that starts mapping. |
| `/app` | Overview | Repository: languages, most depended-on modules, latest snapshot. Knowledge: current facts by subject, open conflicts, recent activity, Atlas load/reset. |
| `/app/ingest` | Add to memory | Map a repository (URL or path, token, branch, commit, file limits, paths, tests), with live stage progress and a summary. Also: add a claim, extract from text, import Graphify, recent claims. |
| `/app/explore` | Explorer | File tree with path filter, language breakdown, most depended-on modules, full-text code search, and a source viewer that jumps to a line. Repository workspaces only. |
| `/app/graph` | Graph | Bounded Cytoscape graph (30–600 nodes) with time travel (now / true on / known on), status, contested toggle, focus + hops, path prefix, node type and relationship filters, zoom/fit, an inspector with neighbours and sources, and Graphify export of the current view. |
| `/app/ask` | Ask | Grounded Q&A with file/line or source citations and an explicit "not enough evidence" answer; time travel; for repositories also change impact and commit comparison. |
| `/app/memory` | Memory | Timeline on valid or transaction time, true-vs-known snapshot for any date, history, the verified audit log, and a full trace for any fact. |
| `/app/conflicts` | Conflicts | Claims side by side with sources, factor bars and weighted scores, the recommendation, keep / keep-open with a rationale, decision history, and resolved conflicts. |

Every source reference in a repository workspace opens the indexed source at
the cited lines. Every screen reads real data from the API; there is no mock data.

## The legacy Streamlit UI

`app.py` is unchanged and still covered by the `AppTest` suite. Its sections:

1. **Overview** — active beliefs grouped by subject, provenance trace selector
   for any active belief, historical counts, **Conflict intelligence** tabs
   (**Open conflicts** and **Decision history & resolved**) with competing claim
   details, factor breakdowns, timelines, `Resolve conflict` / `Keep unresolved`
   actions, and expandable append-only decision audit logs.
2. **Ingest Knowledge** — four tabs:
   - Structured claim (subject, predicate, object, environment, valid time,
     confidence, authority, evidence, optional explicit `source_date`, change mode).
   - Extract from text (rule-based locally, optional Gemini).
   - Import a Graphify `graph.json` (bundled sample or upload).
   - Recent ingestions, including rejects and their reasons.
3. **Knowledge Graph** — live offline Cytoscape.js projection embedded via
   `st.iframe`. Switch between **Current belief**, **As of (valid time)**, and
   **As known (transaction time)**; filter across **Current knowledge**,
   **Historical knowledge**, **Superseded knowledge**, **Contested knowledge**,
   **Retracted knowledge**, and **All knowledge**; filter by environment and
   contested visibility. Current edges are solid, contested edges are red and
   dashed, historical edges are muted dotted. Click any node or edge for an
   inline provenance & version-history popup, or use the Relationship / Entity
   inspector tabs below and download a Graphify-compatible `graph.json`.
4. **Memory Timeline** — three tabs:
   - **Fact timeline** — switch between **Valid time** and **Transaction time**
     axes/ordering, preserving full `[valid_from → valid_to)` intervals,
     `entered MemoryMesh` timestamps, supersession/retraction rationales,
     sources, excerpts, and expandable provenance.
   - **Bitemporal snapshot** — side-by-side comparison of `as_of` (world truth)
     vs. `as_known` (MemoryMesh belief) on any checkpoint date.
   - **Audit log** — verified hash-chained event ledger and payload inspector.
5. **Ask Memory** — context-aware retrieval over recorded facts across all three
   time contexts and environment scopes. Answers cite fact IDs and sources, keep
   contested claims visible, and expose both full source provenance and ranking
   score breakdowns for each supporting fact.
6. **Repository Intelligence** (Phase 1) — ingest any public/private GitHub
   repository URL or local Git directory with branch/commit SHA selection; explore
   bounded lazy code subgraphs (`Codebase Explorer & Graph`); run hybrid FTS5 BM25
   + cosine vector + structural graph Q&A (`Ask Repository`, with explicit
   insufficient-evidence refusal); run reverse dependency/call impact analysis
   (`Impact Analysis`); and diff added/expired structural facts across commits
   (`Commit Comparison & History`).

See [`BACKEND_ARCHITECTURE_AND_WORKFLOW.md`](BACKEND_ARCHITECTURE_AND_WORKFLOW.md)
for detailed backend documentation and visual workflow diagrams.

---

## How it works

### Event-sourced ledger

The `events` table is the source of truth. Every write appends a hash-chained
event whose SHA-256 hash commits to the previous event. Facts, conflicts, status
history, and graph views are projections. `verify_chain()` detects tampering and
is exposed in the sidebar and the Memory Timeline audit tab.

### Bitemporal facts

Each fact has two independent timelines:

- **Valid time** — when the statement was true in the world (`valid_from`,
  `valid_to`, day precision).
- **Transaction time** — when MemoryMesh recorded or changed its belief
  (`recorded_at`, `superseded_at`, status-history timestamps, UTC ISO strings).

`as_known` reconstructs both status (from `fact_status_history`) and pre-supersession
`valid_to` (from `FACT_ASSERTED`/`FACT_CONTESTED` events) so future supersessions
never leak into historical belief snapshots.

### Deterministic arbitration

`src/memorymesh/arbitration.py` scores competing claims using policy-configured
signals: source authority, recency, confidence, evidence corroboration, and
specificity. It produces a recommendation and human-readable factor explanation.
`policies.yaml` disables `auto_resolve` and `allow_llm` by default so genuine
conflicts require explicit human resolution or deferral.

### Conflict integrity

A subject/predicate/scope has at most one open conflict. Additional conflicting
claims extend that conflict (`CONFLICT_EXPANDED`) instead of creating overlapping
ones. Deferrals record `CONFLICT_DEFERRED` events without losing contested state.
If every competing claim is later superseded, the conflict is resolved with the
superseding fact as the winner.

### Predicate policy

`policies.yaml` defines cardinality (`one`/`many`), conflict mode, default
arbitration, and trust weights. Exclusive single-valued predicates (`uses_runtime`,
`uses_cache`, `uses_database`, `owned_by`, `status`) detect overlapping conflicts.
Multi-valued predicates (`depends_on`, `deployed_on`, `has_tag`, `calls`,
`imports`) coexist without creating false value conflicts.

### Entity resolution and provenance

Entities are resolved by normalized label, explicit aliases, and conservative
fuzzy matching (same type, ratio ≥ 95). Every fact must carry at least one
evidence record with a non-empty source URI; unsupported claims are `REJECT`ed.
Evidence stores `source_kind`, `source_uri`, `source_location`, optional explicit
`source_date` (never fabricated if absent), `excerpt`, `content_hash`, `actor`,
`extractor`, and `trust_level`.

### Graph and Graphify interoperability

`src/memorymesh/graph.py` projects facts into a NetworkX `MultiDiGraph` and
Cytoscape JSON. `src/memorymesh/export.py` writes a Graphify-shaped envelope
(`directed`, `multigraph`, `graph`, `nodes`, `links`, `hyperedges`) plus
`graph.memorymesh` metadata and event watermark. `src/memorymesh/graphify.py`
imports Graphify node-link graphs while treating structural code relations as
multi-valued.

---

## Repository map

```text
app.py                         Legacy Streamlit UI
policies.yaml                  Predicate cardinality and arbitration policy
web/                           React 18 + TypeScript + Vite web app
  src/pages/                   Home, Overview, Ingest, Explorer, Graph, Ask, Memory, Conflicts
  src/styles.css               Design system tokens and components
  src/GraphCanvas.tsx          Cytoscape wrapper
helvetica-255/                 Licensed Helvetica files served at /fonts (git-ignored; falls back to Arial)
SUBMISSION/                    Phase 3 submission pack (summary, demo script, tests, deployment, AI disclosure)
docs/diagrams/                 Architecture, arbitration and repository pipeline diagrams
src/memorymesh/
  __init__.py                  Version (2.0.0), OUTCOMES, status constants
  api.py                       Starlette JSON API + background ingestion jobs + SPA host
  config.py                    Paths, default project, MEMORYMESH_DB
  ids.py                       Stable IDs, normalization, scope keys, hashing
  models.py                    Pydantic candidate/evidence/result models
  clock.py                     UTC timestamps, date normalization, overlaps
  db.py                        SQLite connection, migrations, project bootstrap
  migrations/
    001_init.sql               Core bitemporal + ledger schema
    002_repo_intelligence.sql  Phase 1 repo snapshots, file cache, FTS5 & vectors
  events.py                    Hash-chained event append and verification
  store.py                     Write path: record_fact, record_facts_batch, expire_facts
  arbitration.py               Deterministic conflict scoring & explanation
  policy.py                    policies.yaml loader and predicate config
  query.py                     Bitemporal queries, search, provenance, entity_provenance, timeline
  graph.py                     NetworkX projection, Cytoscape JSON & lazy project_subgraph
  export.py                    Graphify-compatible export
  graphify.py                  Graphify import adapter
  extract.py                   Rule-based extraction + optional Gemini
  ai.py                        LocalHashEmbeddingProvider, DeterministicAIProvider & optional Gemini
  repo_query.py                Hybrid repo Q&A, impact BFS, snapshot diff
  repo/
    git_connector.py           GitHub REST/ls-remote metadata, shallow clone, secret scrubbing
    preprocess.py              .gitignore, binary/vendor filters, language & monorepo detection
    docs_config.py             Manifest, Dockerfile, CI, OpenAPI & Markdown analyzers
    ingestor.py                Incremental SHA-256 repo ingestion + FTS5/embedding index
    parsers/                   Pluggable structural parsers (Python AST, JS/TS, Go, Java)
  demo_data.py                 Atlas seeding/reset helpers
demo/
  seed_atlas.jsonl             Atlas scenario
  run_demo.py                  Terminal walkthrough (--no-reset, --resolve)
  scenario.md                  Step-by-step live demo script
  graphify_sample.json         Sample Graphify import
scripts/
  seed_demo.py                 Seeding CLI
  benchmark_phase1_repos.py    Phase 1 5-repo GitHub benchmark runner
  generate_backend_doc.py      DOCX + visual flow diagram generator
assets/cytoscape.min.js        Offline graph rendering
assets/CYTOSCAPE_LICENSE.txt   Cytoscape MIT license
tests/                         85 automated tests (test_api.py: web API; test_demo_mode.py: read-only demo; test_packaging.py: install metadata)
```

### Environment variables

| Variable | Purpose | Default |
|---|---|---|
| `MEMORYMESH_DB` | SQLite database path | `data/memorymesh.db` |
| `MEMORYMESH_PROJECT` | Project id | `atlas` |
| `GEMINI_API_KEY` | Enable optional Gemini extraction & repo Q&A synthesis | unset |
| `GEMINI_MODEL` | Gemini model name | `gemini-2.5-flash` (Q&A), `gemini-1.5-flash` (extraction) |
| `GITHUB_TOKEN` | Optional GitHub PAT for private repos / higher API limits | unset |
| `MEMORYMESH_HOST` | Web API bind address | `127.0.0.1` |
| `MEMORYMESH_PORT` | Web API port (falls back to `PORT`) | `8000` |
| `MEMORYMESH_DEMO_MODE` | `read_only` = public read-only demo with fresh Atlas data | unset (writable) |
| `MEMORYMESH_API` | Where `npm run dev` proxies `/api` | `http://127.0.0.1:8000` |

`app.py` inserts `src/` into `sys.path`; `PYTHONPATH=src` is not required for
the UI, demo scripts, or tests.

---

## Tests and recorded results

```powershell
py -m pytest -q
```

Recorded result on 2026-12-06: **85 passed** (exit code 0). `npm run build` and
both Atlas walkthroughs also passed; details are in
[`SUBMISSION/TEST_RESULTS.md`](SUBMISSION/TEST_RESULTS.md). Phase 1 benchmark
results for 5 real GitHub repositories (`django/django`, `microsoft/vscode`,
`langchain-ai/langchain`, `pytorch/pytorch`, `kubernetes/kubernetes`) are in
`data/phase1_benchmarks.json`; they were not re-run for Phase 3.

Coverage includes:

- All six ingestion outcomes (`ADD`, `SUPERSEDE`, `COEXIST`, `CONFLICT`,
  `REJECT`, `DUPLICATE`), including idempotent re-ingestion with zero audit
  noise across `seed_demo`, `demo/run_demo.py --no-reset`, rejected duplicates,
  and Graphify re-import.
- Bitemporal queries: current, `as_of`, and `as_known` (including `2026-10-12`
  and `2026-10-22` valid-vs-recorded divergence and pre-supersession `valid_to`
  reconstruction), environment scope, and `transaction` vs `valid` timelines.
- Conflict intelligence: open conflict reuse, supersession closing, `Keep unresolved`
  deferrals (`CONFLICT_DEFERRED`), full append-only decision audit trails, and
  human conflict resolution preserving retracted losers.
- Provenance integrity: honest `source_date` (`None` when unrecorded), competing
  claims included in `related_history`, entity provenance across connected facts,
  and SHA-256 hash-chain tamper detection.
- Graphify-compatible export, Graphify import, all 6 Knowledge Graph status
  filters (`current`, `historical`, `superseded`, `contested`, `retracted`, `all`),
  and enriched Cytoscape node/edge payloads.
- Persistence across close/reconnect (`tests/test_persistence.py`).
- Every UI page rendered with Streamlit's `AppTest` without exceptions, plus
  dark Helvetica CSS and CommonMark HTML-block regression checks.
- Web API contracts (`tests/test_api.py`): projects/overview, bounded and
  time-aware graph, cited ask and empty-question error, conflict keep-open then
  resolve with the ledger still verified, sourceless claim rejected, and the
  valid-vs-transaction snapshot.

The web app was also exercised by hand in a browser at 1440px and 390px:
repository mapping with live progress, graph focus/inspector/source drawer,
code search, impact, commit comparison, timeline, snapshot, audit log, claim
rejection, and conflict keep-open/resolve.

---

## Known limitations

This is a local-first engineering prototype, not a multi-tenant production service.

- **No authentication or multi-tenant isolation.** Anyone with local UI/file
  access can read and write.
- **Single local SQLite database.** Suitable for local usage and demos; not for
  concurrent high-throughput multi-user writes.
- **Rule-based extraction is intentionally conservative.** It parses common
  runtime/cache/database statements rather than arbitrary prose; optional Gemini
  extraction was not exercised against a live API key.
- **Valid time is day-precision.** Transaction time is microsecond ISO UTC.
- **There is no MCP server or `memorymesh` CLI.** Use `scripts/seed_demo.py`,
  `demo/run_demo.py`, the web app (`memorymesh-web` / `py -m memorymesh.api`) and `app.py`.
- **UI tables are rendered as HTML** to avoid a pandas/pyarrow dependency.
- **The web API has no authentication** and binds to `127.0.0.1` by default.
  Don't expose it on a network: anyone who can reach it can wipe the database
  (`POST /api/demo/seed` with `reset`) and index any local folder. The full
  blocker list is in [`SUBMISSION/DEPLOYMENT.md`](SUBMISSION/DEPLOYMENT.md). Ingestion jobs live in memory; restarting the
  server forgets running jobs (finished snapshots are in SQLite). One mapping
  runs at a time.
- **The web bundle is one ~740 KB chunk** (Cytoscape is most of it). Fine
  locally; split it before serving over a slow network.
- **The source viewer shows indexed lines only.** Lines outside parsed chunks
  appear as "not in the index".
- **No frontend unit tests.** The web app was tested by hand in a browser; the
  API it calls is covered by `tests/test_api.py`.
- **Tested only on Windows / Python 3.14.5.** Other Python ≥3.11 platforms are
  expected to work but were not verified here.

---

## Licensing and attribution

MemoryMesh is licensed under the Apache License 2.0 (`LICENSE`). See `NOTICE`
and `THIRD_PARTY_NOTICES.md` for required attributions.

Graphify — Copyright 2026 Safi Shamsi and the Graphify contributors — is
licensed under Apache-2.0 with MIT-licensed legacy portions. MemoryMesh
implements a compatible `graph.json` format and independently implements its
memory design; it does not vendor Graphify source. `src/memorymesh/ids.py` and
the export invariants in `src/memorymesh/export.py` are adapted from Graphify
(Apache-2.0). MemoryMesh is not affiliated with or endorsed by Graphify Labs.

This project is not affiliated with other open-source projects that use the
name MemoryMesh (for example the `memorymesh` package on PyPI).

### Related work

Temporal agent memory is an active area. Zep's Graphiti also keeps bi-temporal
edges and invalidates contradicted facts instead of deleting them, and recent
papers study bitemporal contradiction handling (for example TOKI, arXiv
2606.06240). MemoryMesh's own contribution is the combination described above:
six explicit ingestion outcomes, deterministic and explainable arbitration that
leaves the final call to a person, a hash-chained ledger, and repository
mapping that cites file and line.

Cytoscape.js is bundled under the MIT License; see
`assets/CYTOSCAPE_LICENSE.txt`.
