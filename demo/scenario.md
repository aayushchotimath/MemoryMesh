# MemoryMesh Demo Script — Atlas

A 7–10 minute walkthrough verifying bitemporal memory, source provenance,
conflict intelligence, duplicate ingestion integrity, and Graphify
interoperability against the seeded **Atlas** dataset.

## Before you start

```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh
py -m pytest -q                    # expect: 39 passed
py scripts/seed_demo.py --reset    # seed the default app database
py -m streamlit run app.py         # open http://localhost:8501
```

If the UI is already open and you want a clean start, use the sidebar:
**Reset & reseed demo** (tick **I want a clean database** first).

Terminal walkthrough & duplicate integrity verification:

```powershell
py demo/run_demo.py                # resets data/demo_atlas.db and seeds Atlas
py demo/run_demo.py --no-reset     # verifies DUPLICATE no-op handling
```

Expected fresh seed outcomes:

```text
{'ADD': 2, 'SUPERSEDE': 2, 'COEXIST': 1, 'CONFLICT': 1, 'REJECT': 1}
```

Expected `--no-reset` duplicate check outcomes:

```text
{'DUPLICATE': 7}   (Persisted writes: {}, 0 new ledger events)
```

---

## Step 1 — Overview: current belief & conflict intelligence

Open **Overview** in the sidebar.

Point out:

- **Current facts: 4**, **Historical facts: 2**, **Open conflicts: 1**, **Contested claims: 2**
- **Entities: 7**, **Evidence: 6**, **Events: 18**, **Ingestions: 7**

In **Current belief**:

- `backend` shows **Python 3.12** and **Python 3.10**, both highlighted as *contested* with `[!] Competing sources disagree about this subject. Both claims are preserved.`
- `legacy-worker` shows **Python 3.10**, asserted.
- `cache` shows **Valkey**, asserted.
- Use **Trace provenance for an active belief** to expand full evidence, explicit source dates, `entered MemoryMesh` timestamp, arbitration decision, and related historical/competing claims.

In **Conflict intelligence** (`Open conflicts (1)` / `Decision history & resolved (0)`):

- Backend runtime conflict is `high` severity.
- Python 3.12: `score 0.860`, confidence `0.95`, authority `0.90`, source `docs/adr/ADR-012-python-312-migration.md`.
- Python 3.10: `score 0.562`, confidence `0.55`, authority `0.35`, source `slack://atlas-eng/threads/2026-10-18-runtime`.
- Competing claims timeline shows both valid time and transaction time.
- Arbitration recommendation selects **Python 3.12** with explicit factor explanation (higher authority & confidence), while explicitly keeping the conflict open until human confirmation.
- Optional: click **Keep unresolved** with a rationale to log a `CONFLICT_DEFERRED` audit event inside **Decision & audit history** while keeping the conflict open.

---

## Step 2 — Ingest Knowledge: the six outcomes

Open **Ingest Knowledge**.

- Open **Recent ingestions** to see all 7 initial decisions, including the `REJECT` for the unverified Memcached rumor.
- Re-clicking **Seed Atlas demo data** in the sidebar triggers an info banner confirming `7 duplicate(s) skipped; no new writes` (no misleading `ADD` entries).

### Optional live ingestion: conflict expansion & REJECT

In **Structured claim**:

1. Subject: `backend`, Predicate: `uses_runtime`, Object: `Python 3.13`, Environment: `production`, Valid from: `2026-11-02`, Change mode: `assert`, Confidence: `0.70`, Authority: `0.50`, Source URI: `slack://atlas-eng/threads/2026-11-02-runtime`, keep **Attach this source evidence** checked, click **Record claim**.
2. Expected: `CONFLICT` added to the *same* open conflict (`3` competing claims, still `1` open conflict).
3. Uncheck **Attach this source evidence** and submit again: `REJECT` (re-submitting the identical unverified claim produces `DUPLICATE`).

### Demonstrate extraction

Open **Extract from text**, click **Load Atlas example text**, then **Extract claims**. Local rule-based extraction detects entities, predicates, explicit dates, change mode, and sources without calling any external API.

---

## Step 3 — Knowledge Graph: temporal filters & node/edge provenance

Open **Knowledge Graph**.

1. **Current knowledge** (default): `6` nodes, `4` solid/dashed edges (`2` contested red dashed edges for `backend`, `1` solid edge for `legacy-worker` Python 3.10, `1` solid edge for `cache` Valkey).
2. Click any **node** (e.g. `backend` or `Valkey`) to open the Helvetica inline popup showing its claims in view, date span, attached evidence, and full entity version history.
3. Click any **edge** to see the claim statement, confidence/authority, valid time, `entered MemoryMesh` timestamp, source date, evidence excerpt, and lineage version history.
4. Switch **Status filter** to **All knowledge**: shows `7` nodes and `6` edges, adding muted dotted historical edges (`backend -> Python 3.10` superseded, `cache -> Redis` superseded). Also try **Historical knowledge**, **Superseded knowledge**, and **Contested knowledge**.
5. Below the graph, inspect both **Inspect relationship (edge)** and **Inspect entity (node)** tabs, and use **Download Graphify-compatible graph.json** to verify Graphify export.

---

## Step 4 — Memory Timeline: Valid time vs. Transaction time

Open **Memory Timeline**.

1. **Fact timeline**:
   - Shows all 6 facts with distinct **Valid time** (`2026-10-01 → 2026-10-12 (superseded)`) and **Transaction time** (`entered 2026-10-13 09:30 UTC`) boxes, `Why superseded:` explanations, sources, and excerpts.
   - Switch **Axis & order** between **Valid time** and **Transaction time**.
2. **Bitemporal snapshot** tab:
   - Click preset **`2026-10-12`**:
     - Left (**Valid time · `as_of = 2026-10-12`**): `backend` used **Python 3.12** (cutover effective `2026-10-12`).
     - Right (**Transaction time · `as_known = 2026-10-12`**): MemoryMesh still believed `backend` used **Python 3.10**, because `ADR-012` was not entered until `2026-10-13`.
   - Click preset **`2026-10-22`**:
     - Left (**Valid time · `as_of = 2026-10-22`**): `cache` used **Valkey**.
     - Right (**Transaction time · `as_known = 2026-10-22`**): MemoryMesh still believed `cache` used **Redis** (until `ADR-022` entered on `2026-10-23`).
3. **Audit log** tab: shows the verified SHA-256 hash chain and event payloads.

---

## Step 5 — Ask Memory: cited retrieval & provenance

Open **Ask Memory** and click the example questions:

1. **What runtime does the production backend use?** — returns both contested claims (`Python 3.12` and `Python 3.10`) with fact IDs, confidence, sources, expandable **Source provenance & history**, and **Scoring breakdown**.
2. **What does the legacy worker use?** — returns `Python 3.10` (`asserted`, `docs/legacy-worker.md`).
3. **What cache does production use?** — returns `Valkey` (`asserted`, `docs/adr/ADR-022-valkey-migration.md`).
4. Switch **Time context** to **As of (valid time)** (`2026-10-05`) and ask again — returns the historical `Python 3.10` fact from `ADR-001`.

---

## Step 6 — Resolve the conflict & inspect history

Return to **Overview** → **Conflict intelligence**:

1. Select **Python 3.12** under **Claim to keep**.
2. Enter a rationale (e.g., `ADR-012 is the reviewed migration record; the Slack thread is retracted.`).
3. Click **Resolve conflict**.
4. Expected:
   - **Python 3.12** transitions to `confirmed`.
   - **Python 3.10** transitions to `retracted` and remains preserved in **Memory Timeline** and **Knowledge Graph** (`Historical knowledge` / `Retracted knowledge`).
   - Open the **Decision history & resolved (1)** tab to inspect the full `CONFLICT_OPENED` → `CONFLICT_RESOLVED` audit history.

---

## Step 7 — Graphify import/export

Open **Ingest Knowledge** → **Import Graphify** and click **Import Graphify graph** (defaults to `demo/graphify_sample.json`):

- First import: 4 imported links (`ADD`), corroborating existing nodes and adding multi-valued `depends_on` / `calls` edges without creating false conflicts.
- Second import: all 4 report `DUPLICATE` with zero extra ledger events.
