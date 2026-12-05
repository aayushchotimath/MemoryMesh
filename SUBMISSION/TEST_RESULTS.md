# Test results

## 2026-12-06 — public demo at https://memorymesh-demo.onrender.com

Deployed with the Render Blueprint (`render.yaml`, free plan) from branch
`phase-3-readiness` at commit `99ec8d4`. Checked from this machine over HTTPS:

- `/api/health` → 200, `read_only: true`, chain verified, no Gemini key or GitHub token.
- Projects: Atlas only (6 facts). Overview: 1 open conflict, 18 events, chain verified.
- Graph: 6 nodes and 4 edges now.
  - As of 2026-10-05: `backend`, `Python 3.10`.
  - As known on 2026-10-22: shows `Redis`, not Valkey.
- Snapshot 2026-10-12: as of → Python 3.12; as known → Python 3.10.
- Timeline and the audit events load, and the chain is verified.
- Ask:
  - the Python question → 3 cited facts;
  - "Which message queue do we use?" → `insufficient_evidence: true`.
- Pages `/`, `/app`, `/app/graph`, `/app/ask`, `/app/memory` and `/app/conflicts`
  → 200. The JS and CSS bundles load, and their hashes match the local build checked in the browser.
- Writes → all **403**:
  - conflict resolve and defer;
  - `demo/seed` reset;
  - claims, extract, Graphify import;
  - repository metadata and ingest;
  - `DELETE`.

  Afterwards, still 1 open conflict, 18 events and a verified chain.
- `http://` → 301 to `https://`. `/fonts/Helvetica.ttf` returns the HTML page, not a font file.

Checked in a browser on the live site (after the docs redeploy, commit `0a538c9`):

- The read-only banner shows on every page, and "Add to memory" is hidden.
- **Graph** renders. "True on 5 Oct 2026" shows backend → Python 3.10 as a dotted history link.
- **Ask**: the Python question returns both contested claims and the legacy-worker
  fact, each with its source.
- **Memory**: the timeline lists all 6 facts with both dates. The audit log shows
  "Ledger verified" and 18 events.
- **Conflicts**: the open conflict shows its factor bars, scores (0.859 vs 0.561) and
  recommendation. Clicking **Keep "Python 3.12"** shows "This is a read-only public
  demo…" and the conflict stays open.

## 2026-12-06 — read-only demo mode and Render configuration

| Check | Command | Result |
|---|---|---|
| Python test suite | `py -m pytest -q` | **85 passed**, exit 0, 9.6 s |
| Clean frontend install | `cd web; npm ci --include=dev` | Exit 0. npm 12 warned that esbuild's install script was not approved; the build still succeeded |
| Web production build | `npm run build` | **Passed**, exit 0 (JS 742.55 kB, gzip 232.46 kB) |
| Hosted-start simulation | `PORT=10000`, `MEMORYMESH_DEMO_MODE=read_only`, `py -m memorymesh.api` on 127.0.0.1 | Started on port 10000, Atlas seeded into `data/demo_public.db`, health `read_only=true`, chain verified |
| Fail-closed starts | as below | All three refused to start |

New tests:
- `tests/test_demo_mode.py` (26): every write route returns 403. The routes covered:
  - reset/seed, claims, extract, Graphify import;
  - repository lookup and ingest;
  - conflict resolve and keep-open;
  - `PUT`/`DELETE`/`PATCH`, a trailing-slash variant, and `POST` to the SPA.

  Further cases:
  - Atlas reads work: health, overview, graph time travel, timeline, conflicts, ask.
  - The SQLite connection rejects writes.
  - Bodies over 16 KB and chunked bodies are refused.
  - Each start re-seeds fresh data.
  - Bad or missing settings and a missing seed refuse to start.
  - The writable app refuses to bind to `0.0.0.0`.
- `tests/test_packaging.py` (+1): `requirements-web.txt` covers every third-party import.

Fail-closed checks, run by hand:
- `RENDER=true` without demo mode → `Refusing to start: running on Render without MEMORYMESH_DEMO_MODE=read_only.`
- `MEMORYMESH_DEMO_MODE=true` → `Refusing to start: MEMORYMESH_DEMO_MODE must be 'read_only', got 'true'.`
- `MEMORYMESH_HOST=0.0.0.0` without demo mode → `Refusing to bind the writable app to 0.0.0.0 ...`

Against the simulated hosted server:
- `POST /api/conflicts/x/resolve` → 403.
- `POST /api/demo/seed {"reset": true}` → 403.
- `POST /api/ask` → 200 with a cited fact.
- `/app/graph` → 200.
- In the browser, clicking **Keep "Python 3.12"** showed the read-only message and the conflict stayed open.

Public deployment results are recorded in `SUBMISSION/DEPLOYMENT.md` once the URL has been checked.

## 2026-12-05 — Phase 3 readiness

Run on 2026-12-05 on branch `phase-3-readiness` (base `175280e`).
Machine: Windows 11 Home, Python 3.14.5, Node 24.22.1, npm 12.0.2.
Only results observed in this run are recorded here.

## Summary

| Check | Command | Result |
|---|---|---|
| Python test suite (before fixes) | `py -m pytest -q` | 55 passed, exit 0, ~11 s |
| Python test suite (after fixes) | `py -m pytest -q` | **58 passed**, exit 0, 8.8 s |
| Web production build | `cd web; npm run build` | **Passed** (`tsc --noEmit` + `vite build`), exit 0 |
| Atlas walkthrough, fresh | `py demo/run_demo.py` | **Passed**, exit 0 |
| Atlas walkthrough, re-run | `py demo/run_demo.py --no-reset` | **Passed**, exit 0; `{'DUPLICATE': 7}`, `Persisted writes: {}` |
| Web API smoke test | API on a throwaway copy of `demo_atlas.db` | **Passed** (details below) |
| Browser check | Conflicts page, resolve in the UI | **Passed** |

## Python tests

58 tests in 13 files. The 3 new tests are in `tests/test_packaging.py`. They check
that every third-party import is declared in `pyproject.toml` and `requirements.txt`,
that console scripts resolve, and that the package version matches `memorymesh.__version__`.
Before the fix in this commit, they failed on the undeclared `numpy`, the version
mismatch (`0.1.0` vs `2.0.0`) and a `memorymesh.cli:main` script whose module doesn't exist.

The interpreter prints `Could not find platform independent libraries <prefix>` on
start-up. This is a warning from the local Python install and does not affect results.

## Web build

```text
dist/index.html                   0.88 kB │ gzip:   0.50 kB
dist/assets/index-Da7lbk1I.css   33.83 kB │ gzip:   7.60 kB
dist/assets/index-CzO2rscX.js   742.15 kB │ gzip: 232.30 kB
✓ built in 1.11s
```

Warnings: the three `/fonts/Helvetica*.ttf` references "didn't resolve at build
time" — expected, they are served at runtime by the API when `helvetica-255/` exists.
The JavaScript bundle is a single 742 kB chunk (Cytoscape is most of it).

## Atlas walkthrough (`demo/run_demo.py`)

- Fresh seed outcomes: `{'ADD': 2, 'SUPERSEDE': 2, 'COEXIST': 1, 'CONFLICT': 1, 'REJECT': 1}`.
- Projection: 6 facts (4 current, 2 historical, 2 contested), 7 entities, 6 evidence
  records, 1 open conflict, 18 events, hash chain verified.
- Valid time: as of 2026-10-05 → backend Python 3.10; as of 2026-10-12 → Python 3.12.
- Transaction time: as known on 2026-10-12 → backend Python 3.10; as known on
  2026-10-20 → cache Redis.
- Conflict: Python 3.12 scored 0.859 vs Python 3.10 0.561 (margin 0.298);
  recommendation Python 3.12, not auto-resolved. Resolution simulated in an
  isolated copy; post-resolution chain verified.
- Re-run with `--no-reset`: 7 duplicates, no writes, no new events.

Both the walkthrough and the test suite rewrite the tracked `data/demo_graph.json`
with new IDs and timestamps. The file was restored after each run, so this commit
does not include it.

## Web API and browser smoke test

API started on port 8010 against a temporary copy of `data/demo_atlas.db`, then stopped and deleted.

- `/api/health`: version 2.0.0, chain verified, Gemini off, no GitHub token.
- `/api/overview?project=atlas`: chain verified, 1 open conflict.
- `/api/snapshot` for 2026-10-12: *as of* backend Python 3.12; *as known* backend Python 3.10.
- `/api/ask`, "What Python version does the production backend use?": 3 cited facts.
- `/api/ask`, "Which message queue do we use?": `insufficient_evidence = true`.
- `/api/graph` time travel: as of 2026-10-05 shows only backend and Python 3.10;
  as known on 2026-10-22 shows Redis, not Valkey.
- In the browser, **Keep "Python 3.12"** on `/app/conflicts` closed the conflict
  (Open 0, Resolved 1); the chain was still verified afterwards.

## Not covered

- No frontend unit or end-to-end tests; the browser check above was manual.
- Live repository mapping was not re-run for this commit (needs the network).
  Repository workspaces were checked earlier in the session, not in this run.
- Optional Gemini paths were not run against a live API key.
- The Phase 1 five-repository benchmark (`scripts/benchmark_phase1_repos.py`) was
  not re-run; `data/phase1_benchmarks.json` holds earlier results.
- macOS and Linux were not tested.
