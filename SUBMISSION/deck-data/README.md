# Deck data

Every chart and number in the submission deck comes from these files.

| File | Source |
|---|---|
| `atlas_outcomes.csv` | `py demo/run_demo.py` (first run) and `--no-reset` (re-run), 2026-12-05 |
| `conflict_scores.csv` | `GET /api/conflicts?project=atlas` → `recommendation.scores` (weights from `policies.yaml`) |
| `atlas_state.csv`, `atlas_timeline.csv` | Fresh Atlas seed (`demo/seed_atlas.jsonl`), `demo/run_demo.py` output |
| `live_demo_checks.csv`, `live_demo_requests.csv` | Requests sent to https://memorymesh-demo.onrender.com on 2026-12-06 |
| `starlette_run.csv`, `starlette_relationships.csv`, `starlette_entity_types.csv` | Local mapping of `encode/starlette` (snapshot table of the local test database) |
| `tests_by_file.csv` | `py -m pytest --collect-only`; full run: 85 passed on 2026-12-06 |
