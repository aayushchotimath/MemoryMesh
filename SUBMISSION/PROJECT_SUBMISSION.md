# MemoryMesh — Project Submission

**Understand any codebase. Remember why it works.**

- Repository: <https://github.com/aayushchotimath/MemoryMesh>
- Live demo: <https://memorymesh-demo.onrender.com> (read-only Atlas demo; first visit after 15 idle minutes takes about a minute)
- Demo video: <https://github.com/aayushchotimath/MemoryMesh/blob/main/docs/media/walkthrough.mp4> (3:41, narrated, subtitled)
- Version: 2.0.0 · Licence: Apache-2.0 · Status as of 2026-12-05: local-first prototype

## Problem

Engineering knowledge goes stale silently. A README says one runtime, an ADR says
another, and a Slack thread says a third. Code search finds every mention, but it
can't tell you which statement is current, when it became true, when the team
learned it, or which source to believe. New engineers piece this together by hand,
and most tools overwrite the old answer when a new one arrives, so the history of
*why* is lost.

## Solution

MemoryMesh turns a repository and the team's written claims into a knowledge graph
in which every edge is a **fact** with:

- a **source** (file and line, document, or conversation) — facts with no source are rejected;
- **two dates** — when it became true in the world (valid time) and when MemoryMesh
  learned it (transaction time);
- a **status** — current, superseded, contested or retracted. Nothing is deleted.

When two sources disagree, MemoryMesh keeps both, opens a conflict, scores the
claims, explains a recommendation, and waits for a person to decide. Every change
is appended to a SHA-256 hash-chained ledger that can be verified end to end.

## Implemented features (verified in this commit)

| Area | What works | Where |
|---|---|---|
| Ingestion outcomes | `ADD`, `SUPERSEDE`, `COEXIST`, `CONFLICT`, `REJECT`, `DUPLICATE` | `store.py`, `arbitration.py` |
| Bitemporal queries | current, `as_of` (valid time), `as_known` (transaction time) | `query.py` |
| Conflict handling | deterministic scoring on authority, recency, confidence, corroboration and specificity; resolve or keep open with a rationale; decision history | `arbitration.py`, `policies.yaml` |
| Audit ledger | append-only, hash-chained events; `verify_chain()` | `events.py` |
| Repository mapping | GitHub URL, `owner/repo` or local folder; branch/commit; incremental re-mapping by SHA-256; Python, JavaScript/TypeScript, Go and Java parsers; docs and config analysers | `repo/` |
| Repository Q&A | full-text search over indexed chunks, local hash embeddings, structural facts; cites file and line, or answers "not enough evidence" | `repo_query.py`, `ai.py` |
| Impact and compare | reverse dependency/call impact; fact diff between two mapped commits | `repo_query.py` |
| Graph | bounded Cytoscape view (10–600 nodes), time travel, status and type filters, focus and hops, inspector, Graphify-compatible export | `graph.py`, `web/src/pages/Graph.tsx` |
| Graphify interop | import and export `graph.json` | `graphify.py`, `export.py` |
| Web app | Home, Overview, Add to memory, Explorer, Graph, Ask, Memory, Conflicts | `web/` |
| Legacy UI | Streamlit app, still covered by `AppTest` | `app.py` |

## Actual stack

Confirmed from the code and the versions installed on the test machine.

- **Backend:** Python ≥ 3.11 (tested on 3.14.5), Starlette + Uvicorn JSON API
  (`src/memorymesh/api.py`), SQLite with WAL and FTS5, Pydantic, NetworkX, NumPy,
  RapidFuzz, PyYAML, python-dateutil.
- **Frontend:** React 18.3.1, TypeScript 5.8.3, Vite 6.4.1 (Rollup replaced by
  `@rollup/wasm-node`), Cytoscape.js 3.33.4. Built to `web/dist` and served by the API.
- **Legacy UI:** Streamlit (`app.py`).
- **Tests:** pytest.

## Architecture

```text
 Sources ──► Ingestion ──► Arbitration ──► Event ledger (hash-chained, append-only)
 (repo files,  (parsers,     (ADD / SUPERSEDE /        │
  claims,       rule-based    COEXIST / CONFLICT /     ▼
  text,         extraction,   REJECT / DUPLICATE)   Projections in SQLite
  Graphify)     Graphify)                           (facts, entities, evidence,
                                                     conflicts, FTS5 index)
                                                        │
                                       Starlette JSON API (/api/*)
                                                        │
                                       React web app (served at /, /app/*)
```

The `events` table is the source of truth; facts, conflicts and graph views are
projections of it. Details: `ARCHITECTURE.md` (§3.6 covers the web layer) and
`BACKEND_ARCHITECTURE_AND_WORKFLOW.md`.

## AI use

MemoryMesh is **deterministic by default** and needs no API key. Conflict
recommendations, rule-based extraction, local hash embeddings and Q&A synthesis
all run offline. Google Gemini is optional for text extraction, Q&A synthesis and
embeddings, and was not exercised against a live key for this submission. Full
detail: [`AI_DISCLOSURE.md`](AI_DISCLOSURE.md).

## Datasets

| Dataset | What it is | In Git |
|---|---|---|
| Atlas (`demo/seed_atlas.jsonl`) | A **fictional** team's decisions: 6 sourced claims and 1 unsourced rumour | Yes |
| Graphify sample (`demo/graphify_sample.json`) | Small sample graph for the import path | Yes |
| Phase 1 benchmark results (`data/phase1_benchmarks.json`) | Earlier timings for 5 public GitHub repositories | Yes (results only; not re-run for this commit) |
| Mapped repositories | Local SQLite databases created by mapping public repositories (e.g. `encode/starlette`, `pallets/itsdangerous`) or this project | **No** — local databases are git-ignored |

No personal data is used. Mapped repositories are public open-source code or the
author's own repository.

## Known limits

- No authentication, no authorisation, no multi-tenant isolation. The API binds to
  `127.0.0.1` and must not be exposed (see `DEPLOYMENT.md`).
- Single local SQLite file; ingestion jobs are tracked in memory and one mapping
  runs at a time.
- Rule-based extraction recognises a narrow set of statements (runtime, cache,
  database and similar). Optional Gemini paths are untested against a live key,
  and the two Gemini code paths default to different model names (see `AI_DISCLOSURE.md`).
- Valid time is day precision.
- Snapshot counters (`symbols_extracted`, `relationships_extracted`) count only
  the files parsed in that run, so a re-map with no changed files reports 0 even
  though the graph keeps every earlier fact.
- No frontend unit tests; the web app is checked by hand and through its API tests.
- The licensed Helvetica files are not in Git; a fresh clone falls back to Arial.
- Tested on Windows 11 only.
