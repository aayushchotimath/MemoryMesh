# Deployment

**Status (2026-12-05): local only. Do not host this build on a network.**
The API has no authentication, and several endpoints can read the host's files or
erase all data (see "Blockers"). Demo URL: `<DEMO_URL — not deployed>`.

## Run locally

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
| `MEMORYMESH_HOST` | `api.py` | `127.0.0.1` | Bind address — keep it on loopback |
| `MEMORYMESH_PORT` | `api.py` | `8000` | Port |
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

## Blockers before any hosting

Each item below was confirmed in the code and must be fixed before the app is
reachable by anyone else.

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

1. Turn off the reset endpoint and local-path ingestion behind a `HOSTED` mode flag.
2. Add authentication, roles, CSRF protection, HTTPS and a reverse proxy.
3. Add rate limits and job and size caps, and move the Gemini key to a header.
4. Add a persistent volume, backups, and a single-worker deployment (or a job queue).
5. Only then: a private, invite-only staging environment, before anything public.
