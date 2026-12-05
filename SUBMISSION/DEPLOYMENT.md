# Deployment

MemoryMesh runs in two separate modes:

| | Local app | Public demo |
|---|---|---|
| Where | Your machine, `127.0.0.1` only | Render free web service (`render.yaml`) |
| Data | Your SQLite file (`data/memorymesh.db` by default) | Fresh Atlas, seeded from `demo/seed_atlas.jsonl` on every start |
| Writes | All features: map repositories, add claims, resolve conflicts | **Refused by the API** (HTTP 403) |
| Setting | `MEMORYMESH_DEMO_MODE` unset | `MEMORYMESH_DEMO_MODE=read_only` |

Demo URL: <https://memorymesh-demo.onrender.com> (Render free plan; deployed from `phase-3-readiness` and checked on 2026-12-06).

The writable app has no authentication and must never be hosted. Everything under
"Blockers" below still applies to it.

## Public read-only demo

### What demo mode does (`src/memorymesh/api.py`)

- **Writes are refused before any handler runs.** Only `GET`/`HEAD` and three
  read-only `POST` routes are allowed: `/api/ask`, `/api/impact` and `/api/compare`.
  Everything else returns 403 with `"read_only": true`. That covers repository
  mapping and lookup, claims, text extraction, Graphify import, database
  reset/seed, and conflict resolve and keep-open.
- **The database is opened read-only** (`mode=ro`), so a write that got past the
  first check would still fail.
- **Request bodies are capped** at 16 KB; chunked bodies are refused.
- **Fresh data on every start.** The Atlas database is rebuilt from the bundled
  seed and checked: it must have facts and a verified hash chain. Nothing is
  committed; the generated `data/demo_public.db` is git-ignored.
- **It fails closed.** The service refuses to start if:
  - `MEMORYMESH_DEMO_MODE` has any value other than `read_only`;
  - it runs on Render (`RENDER` is set) without that setting;
  - the seed file is missing, or seeding produces no facts or a broken chain.
- **The writable app won't bind publicly.** Binding to anything other than
  `127.0.0.1`, `localhost` or `::1` is refused unless demo mode is on.
- **No secrets.** No Gemini or GitHub key is needed or set, and the licensed
  fonts are not in Git, so the demo uses the Arial fallback.
- **UI.** Shows a read-only banner and hides "Add to memory". This is only a
  convenience; the API enforces the rules.

### Render configuration (`render.yaml`)

One free Python web service builds the React app and runs the API.

- Build: `pip install -r requirements-web.txt && cd web && npm ci --include=dev && npm run build`
  (`requirements-web.txt` leaves out Streamlit and pytest).
- Start: `python -m memorymesh.api`, which binds `0.0.0.0` on Render's `PORT`.
- Health check: `/api/health`, which also verifies the ledger.
- Environment: `MEMORYMESH_DEMO_MODE=read_only`, `MEMORYMESH_HOST=0.0.0.0`,
  `PYTHONPATH=src`, `PYTHON_VERSION=3.14.10`.
- Branch `phase-3-readiness`. It redeploys on each push to that branch.

To deploy: in the Render dashboard, choose **New → Blueprint**, connect GitHub,
pick `aayushchotimath/MemoryMesh` and branch `phase-3-readiness`, then
**Deploy Blueprint**. Choose the free plan; no payment method is needed.

### Try demo mode locally

This uses its own database (`data/demo_public.db`), so your local data is untouched.

```powershell
$env:PYTHONPATH = "src"
$env:MEMORYMESH_DEMO_MODE = "read_only"
$env:MEMORYMESH_PORT = "8010"
py -m memorymesh.api          # http://127.0.0.1:8010/app, read-only
Remove-Item Env:MEMORYMESH_DEMO_MODE, Env:MEMORYMESH_PORT   # back to the writable app afterwards
```

### Free-plan limits

Checked against Render's documentation on 2026-12-06.

- **Spins down after 15 minutes without traffic.** The next visit waits about
  one minute while it starts again.
- **Data resets.** The filesystem is ephemeral and wiped on every spin-down,
  restart or redeploy. Demo mode re-seeds Atlas each time, so this is expected.
- **Small instance.** 0.1 CPU and 512 MB RAM; a single instance; no persistent disk.
- **750 free instance hours per workspace per month.** Render suspends free
  services if they run out.
- **May restart at any time.** Render may restart a free service whenever it chooses.

## Run locally (writable)

Requirements: Python ≥ 3.11 (tested on 3.14.5) and Node 20+ (tested on 24.22.1).
Commands below are for Windows PowerShell.

```powershell
cd C:\Users\Aayush\Desktop\MemoryMesh
py -m pip install -r requirements.txt

# Build the web app (once, or after frontend changes)
cd web
npm install
npm run build
cd ..

# Optional: seed Atlas into data/memorymesh.db (the homepage can also do this)
py scripts/seed_demo.py --reset

# Start the API and web app on http://127.0.0.1:8000
$env:PYTHONPATH = "src"
py -m memorymesh.api
```

Open <http://127.0.0.1:8000/app>. For frontend hot reload, keep the API running
and run `cd web; npm run dev`, then open <http://localhost:5173>.

### Configuration (from the code)

| Variable | Read in | Default | Purpose |
|---|---|---|---|
| `MEMORYMESH_DB` | `config.py`, `api.py`, `app.py` | `data/memorymesh.db` | SQLite file |
| `MEMORYMESH_PROJECT` | `config.py`, `app.py` | `atlas` | Default project |
| `MEMORYMESH_HOST` | `api.py` | `127.0.0.1` | Bind address. Anything other than loopback is refused unless demo mode is on |
| `MEMORYMESH_PORT` | `api.py` | `8000` | Port (takes precedence over `PORT`) |
| `PORT` | `api.py` | unset | Port provided by hosts such as Render (10000 there) |
| `MEMORYMESH_DEMO_MODE` | `api.py` | unset (writable) | `read_only` turns on the public demo; any other value refuses to start |
| `MEMORYMESH_API` | `web/vite.config.ts` | `http://127.0.0.1:8000` | Dev-server proxy target |
| `GITHUB_TOKEN` | `api.py`, `repo/git_connector.py` | unset | Private repositories, higher GitHub rate limits |
| `GEMINI_API_KEY` | `ai.py`, `extract.py` | unset | Turns on optional Gemini paths |
| `GEMINI_MODEL` | `ai.py`, `extract.py` | `gemini-2.5-flash` (Q&A) / `gemini-1.5-flash` (extraction) | Gemini model |
| `GIT_SSL_CAINFO` | `repo/git_connector.py` | unset | Custom CA bundle for git |

### Data and files

- Everything is stored in one SQLite file (WAL mode); back it up with the API stopped.
- `data/*.db` is git-ignored, so mapped repositories and decisions stay on the machine.
- Fonts: `helvetica-255/` is licensed and not in Git. Without it the `/fonts`
  route is skipped and the app falls back to Arial.

## Blockers before hosting the writable app

Each item below was confirmed in the code. All of them apply to the full writable
app. The read-only demo handles 2, 3 and 4 by refusing every write route, and
avoids 6, 9–12 and 14 because it holds no secrets and only seeded data. Items 1,
5, 7, 8, 13, 15 and 16 still need work before the writable app can be hosted.

### Security

1. **No authentication or authorisation.** Every `/api/*` route, including writes,
   is open. Add user accounts or SSO, session or token auth, and per-project roles
   (read, write, resolve conflicts, admin).
2. **Unauthenticated data wipe.** `POST /api/demo/seed` with `{"reset": true}` deletes
   and recreates the whole database. Disable it outside local demo mode, or
   restrict it to admins.
3. **Host file access.** `POST /api/repo/ingest` and `/api/repo/metadata` accept
   any local directory path. The indexed files are then readable through
   `/api/repo/source` and `/api/repo/search`. Hosted builds must accept GitHub URLs
   only, or an allow-listed workspace directory.
4. **Outbound requests and resource use.** Mapping clones repositories and calls
   the GitHub API on request, with up to 10,000 files per job. Graph export can
   return 5,000 nodes. Add per-user rate limits, quotas, job timeouts, disk limits
   and clone-size caps.
5. **CSRF and origin checks.** Write endpoints accept JSON POSTs with no CSRF
   protection. Once auth uses cookies, add CSRF tokens or strict `SameSite`
   cookies with an origin check.
6. **Secrets handling.**
   - A GitHub token can be sent in the request body. It is kept for one request
     and scrubbed from logs, but hosted use needs a proper secret store and
     per-user tokens.
   - The Gemini key is sent as a `?key=` URL parameter (`ai.py`, `extract.py`).
     Move it to the `x-goog-api-key` header so it can't leak through logs.
7. **Transport and headers.** Serve only over HTTPS behind a reverse proxy. Add
   security headers (CSP, HSTS, `X-Content-Type-Options`) and request size limits.
8. **Ledger guarantees.** The hash chain makes tampering *detectable*, not
   impossible: anyone with write access to the file can rewrite it. For audit use,
   anchor chain heads externally or keep signed backups.

### Persistence and operations

9. **Single SQLite file, single process.** Ingestion jobs live in a Python dict
   (`_JOBS`) and only one mapping runs at a time. Running more than one worker
   splits job state. Either pin to one process on a persistent volume, or move to
   a server database and a job queue.
10. **Durable storage.** Hosted containers often have ephemeral disks. Mount a
    persistent volume, schedule backups (`sqlite3 .backup`), and test restores.
11. **Job recovery.** A restart forgets running jobs. Finished snapshots are kept,
    but interrupted ones need to be detectable and retryable.
12. **Multi-tenancy.** Projects share one database with no isolation. Add tenant
    scoping to every query, or use one database per tenant.
13. **Observability.** There are no health metrics beyond `/api/health`, no
    structured logs and no error tracking.

### Product and licensing

14. **Fonts.** Hosting must not serve the licensed Helvetica files unless the
    licence allows web embedding. Use a licensed web font or the Arial fallback.
15. **Bundle size.** The single 742 kB JavaScript chunk should be split
    (lazy-load Cytoscape) before serving over slow networks.
16. **Platform coverage.** Only Windows 11 has been tested.

## Suggested order

1. Done for the demo: `MEMORYMESH_DEMO_MODE=read_only` blocks every write.
   A hosted *writable* build still needs everything below.
2. Add authentication, roles, CSRF protection, HTTPS and a reverse proxy.
3. Add rate limits and job and size caps, and move the Gemini key to a header.
4. Add a persistent volume, backups, and a single-worker deployment (or a job queue).
5. Only then: a private, invite-only staging environment, before anything public.
