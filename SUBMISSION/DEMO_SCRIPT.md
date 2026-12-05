# Demo script

About 6–8 minutes. Everything shown is the real app running locally against real
data; nothing is mocked. Video: `<VIDEO_URL>`.

## Before recording

```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh
py demo/run_demo.py                          # fresh Atlas in data/demo_atlas.db
$env:MEMORYMESH_DB = "$PWD\data\demo_atlas.db"
$env:PYTHONPATH = "src"
py -m memorymesh.api                         # http://127.0.0.1:8000
```

- `py demo/run_demo.py` resets `data/demo_atlas.db`, so the conflict starts open.
- Use a 1440px-wide window. Keep a second browser tab on the main database
  (`data/memorymesh.db`) if you will show a repository; it is preloaded (below).

## 1. The problem (30 s) — Homepage `/`

**Show:** the headline and the "Why it's different" panel.

**Say:** "Search finds every line that mentions Python. It can't tell you which
version production runs today, since when, or which source to trust. MemoryMesh
keeps that context."

## 2. Current belief, with sources (60 s) — `/app` Overview (Atlas)

**Show:** current facts grouped by subject, the open-conflict banner, the
"hash chain verified" counter. Click **Trace source** on `backend uses runtime Python 3.12`.

**Say:** "Atlas is a fictional team. Every fact here carries its source and two
dates: when it became true and when we learned it. Facts without a source are
rejected — the Memcached rumour never made it in."

## 3. Time travel (90 s) — `/app/graph` and `/app/memory`

**Show on Graph:** switch **Now → True on 5 Oct 2026**: the backend runs Python 3.10.
Switch **Known on 22 Oct 2026**: the cache is still **Redis**.

**Show on Memory → Snapshot**, date **2026-10-12**: *true on* says Python 3.12,
*known on* says Python 3.10.

**Say:** "The migration happened on 12 October, but the ADR was only recorded on
the 13th. MemoryMesh separates what was true from what we knew, so you can
explain a past decision with the information the team actually had."

## 4. Conflict handling (90 s) — `/app/conflicts`

**Show:** the two claims side by side — ADR-012 (reviewed, Python 3.12) against a
Slack message (untrusted, Python 3.10) — the factor bars, the weighted scores
(0.86 vs 0.56) and the recommendation. Click **Keep "Python 3.12"**, then open
**Resolved** and **Decision history**.

**Say:** "Both claims are kept. MemoryMesh explains why it recommends the ADR —
higher authority and confidence — but never resolves on score alone. A person
decides, and the decision goes into the audit log." Then show **Memory → Audit**
with the chain still verified.

## 5. Ask (45 s) — `/app/ask`

**Ask:** "What Python version does the production backend use?" → cited answer.
**Ask:** "Which message queue do we use?" → *not enough evidence*.

**Say:** "When the evidence isn't there, it says so instead of guessing."

## 6. Repositories (90 s) — switch workspace to a mapped repository

> **Say this plainly:** "This repository was mapped before the recording; I'm
> showing the stored result, not a live ingestion."

**Show:** Overview (languages, most-depended-on modules, latest snapshot), then
Explorer (search a symbol, open the file at the line), then Graph (focus a class,
open the inspector and its source), then Ask → **Impact** on a module.

Optional live mapping, only if the network is reliable: on **Add to memory →
Map a repository**, enter `pallets/itsdangerous` (small; about 50 files) and show
the stage progress. Do not present a preloaded repository as live.

## 7. Close (20 s)

**Say:** "Every fact is sourced, dated twice, and never silently overwritten.
It runs on one machine with no account, and no paid API is needed."

## Reset after a take

Stop the API first (Ctrl+C), because the reset replaces the database file, then:

```powershell
py demo/run_demo.py      # re-seeds data/demo_atlas.db; the conflict is open again
py -m memorymesh.api
```
