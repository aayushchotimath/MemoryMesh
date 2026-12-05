# Test results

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
