"""HTTP JSON API for the MemoryMesh web app (Phase 2).

A thin adapter over the existing backend: every endpoint calls the same
functions the Streamlit UI and tests use (``query``, ``store``, ``graph``,
``repo_query``, ``repo.ingestor``). It adds no new storage and changes no
write-path behaviour. Run with::

    py -m memorymesh.api            # serves API + built web app on :8000
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__
from . import query as q
from .config import DATA_DIR, PROJECT_ROOT as ROOT, db_path, project_id as default_project_id
from .db import connect, init_db
from .demo_data import ATLAS_JSONL, reset_database, seed_atlas, seed_demo
from .events import verify_chain
from .export import graphify_payload
from .extract import extract_rule_based, extract_with_gemini, gemini_available
from .graph import GRAPH_STATUS_FILTERS, project_subgraph, to_cytoscape
from .graphify import import_graphify
from .models import CandidateFact, EvidenceIn
from .policy import all_predicates
from .repo.git_connector import (
    fetch_github_metadata,
    list_commit_history,
    parse_repo_source,
    redact_secrets,
)
from .repo.ingestor import ingest_repository
from .repo.preprocess import PreprocessConfig
from .repo_query import analyze_impact, ask_repository, compare_snapshots, list_repo_snapshots
from .store import keep_conflict_unresolved, record_fact, resolve_conflict

WEB_DIST = ROOT / "web" / "dist"
FONT_DIR = ROOT / "helvetica-255"
GRAPHIFY_SAMPLE = ROOT / "demo" / "graphify_sample.json"
ACTIVE = ("asserted", "confirmed", "contested")
HISTORICAL = ("superseded", "retracted", "expired")


# ---------------------------------------------------------------------------
# Plumbing
# ---------------------------------------------------------------------------


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _db_file() -> Path:
    return Path(os.environ.get("MEMORYMESH_DB") or db_path())


# ---------------------------------------------------------------------------
# Read-only public demo mode
# ---------------------------------------------------------------------------

DEMO_MODE_ENV = "MEMORYMESH_DEMO_MODE"
DEMO_DB_DEFAULT = DATA_DIR / "demo_public.db"
# In demo mode every non-GET request is refused except these, which only read.
DEMO_READ_ONLY_POSTS = frozenset({"/api/ask", "/api/impact", "/api/compare"})
DEMO_MAX_BODY = 16 * 1024
DEMO_REFUSAL = "This is a read-only public demo. Run MemoryMesh locally to add or change data."


def demo_mode() -> bool:
    """True when the read-only demo is on. Fails closed on any ambiguous setting."""

    raw = os.environ.get(DEMO_MODE_ENV, "").strip().lower()
    if not raw:
        if os.environ.get("RENDER"):
            # Render sets RENDER=true. Never serve the writable app publicly by accident.
            raise RuntimeError(
                f"Refusing to start: running on Render without {DEMO_MODE_ENV}=read_only."
            )
        return False
    if raw != "read_only":
        raise RuntimeError(f"Refusing to start: {DEMO_MODE_ENV} must be 'read_only', got {raw!r}.")
    return True


def prepare_demo_database() -> Path:
    """Recreate the Atlas database from the bundled seed. Raises if anything is missing."""

    if not ATLAS_JSONL.is_file():
        raise RuntimeError(f"Refusing to start demo mode: seed data not found at {ATLAS_JSONL}.")
    path = _db_file() if os.environ.get("MEMORYMESH_DB") else DEMO_DB_DEFAULT
    os.environ["MEMORYMESH_DB"] = str(path)
    pid = default_project_id()
    seed_atlas(path, pid, reset=True)
    conn = connect(path)
    try:
        facts = conn.execute("SELECT COUNT(*) FROM facts WHERE project_id=?", (pid,)).fetchone()[0]
        ok, _ = verify_chain(conn)
        # Read-only connections can't open a WAL database without its -shm file.
        conn.execute("PRAGMA journal_mode=DELETE")
    finally:
        conn.close()
    if not facts or not ok:
        raise RuntimeError("Refusing to start demo mode: the Atlas seed produced no facts or a broken ledger.")
    return path


DEMO = demo_mode()


def _conn() -> sqlite3.Connection:
    path = _db_file()
    if DEMO:
        # Second line of defence: the database itself refuses writes in demo mode.
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn
    if not path.exists():
        init_db(path, project=default_project_id())
    return connect(path)


class ReadOnlyDemoMiddleware:
    """Reject every request that could change data, before it reaches a handler."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            method = scope["method"].upper()
            path = scope["path"].rstrip("/") or "/"
            headers = dict(scope.get("headers") or [])
            refused: tuple[int, str] | None = None
            if method not in {"GET", "HEAD"}:
                if method != "POST" or path not in DEMO_READ_ONLY_POSTS:
                    refused = (403, DEMO_REFUSAL)
                else:
                    try:
                        size = int(headers.get(b"content-length", b"0"))
                    except ValueError:
                        size = DEMO_MAX_BODY + 1
                    if size > DEMO_MAX_BODY or b"transfer-encoding" in headers:
                        refused = (413, "Request body too large for the public demo.")
            if refused:
                response = _json({"error": refused[1], "read_only": True}, refused[0])
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _json(data: Any, status: int = 200) -> Response:
    body = json.dumps(data, default=str, ensure_ascii=False)
    return Response(body, status_code=status, media_type="application/json")


def endpoint(fn: Callable[..., Any]) -> Callable[[Request], Any]:
    """Run a sync handler in a worker thread with a fresh SQLite connection."""

    async def handler(request: Request) -> Response:
        body: dict[str, Any] = {}
        if request.method in {"POST", "PUT"}:
            try:
                raw = await request.body()
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return _json({"error": "The request body isn't valid JSON."}, 400)

        def run() -> Any:
            conn = _conn()
            try:
                return fn(conn, request, body)
            finally:
                conn.close()

        try:
            result = await run_in_threadpool(run)
        except ApiError as exc:
            return _json({"error": str(exc)}, exc.status)
        except ValidationError as exc:
            msgs = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
            return _json({"error": f"Check these fields: {msgs}"}, 422)
        except ValueError as exc:
            return _json({"error": redact_secrets(str(exc))}, 400)
        except Exception as exc:  # pragma: no cover - surfaced to the UI
            return _json({"error": redact_secrets(f"{type(exc).__name__}: {exc}")}, 500)
        if isinstance(result, Response):
            return result
        return _json(result)

    return handler


def _qp(request: Request, name: str, default: str | None = None) -> str | None:
    value = request.query_params.get(name)
    return value.strip() if value and value.strip() else default


def _project(request: Request, body: dict[str, Any] | None = None) -> str:
    pid = (body or {}).get("project") or _qp(request, "project") or default_project_id()
    return str(pid)


def _bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).lower() in {"1", "true", "yes", "on"}


def _int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def _is_repo(conn: sqlite3.Connection, pid: str) -> bool:
    row = conn.execute("SELECT 1 FROM repositories WHERE project_id=? LIMIT 1", (pid,)).fetchone()
    return bool(row)


# ---------------------------------------------------------------------------
# Workspace
# ---------------------------------------------------------------------------


def _repo_row(conn: sqlite3.Connection, pid: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM repositories WHERE project_id=? ORDER BY updated_at DESC LIMIT 1", (pid,)
    ).fetchone()
    if not row:
        return None
    out = dict(row)
    try:
        out["metadata"] = json.loads(out.pop("metadata_json") or "{}")
    except json.JSONDecodeError:
        out["metadata"] = {}
    snaps = list_repo_snapshots(conn, pid)
    out["latest_snapshot"] = snaps[0] if snaps else None
    out["snapshot_count"] = len(snaps)
    return out


def health(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    ok, bad = verify_chain(conn)
    return {
        "version": __version__,
        "db": _db_file().name,
        "chain_verified": ok,
        "chain_bad_seq": bad,
        "gemini": gemini_available(),
        "github_token": bool(os.environ.get("GITHUB_TOKEN")),
        "default_project": default_project_id(),
        "read_only": DEMO,
    }


def projects(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    rows = conn.execute("SELECT project_id, name, created_at FROM projects ORDER BY created_at").fetchall()
    items = []
    for row in rows:
        pid = row["project_id"]
        repo = _repo_row(conn, pid)
        items.append(
            {
                "project_id": pid,
                "name": row["name"] or pid,
                "kind": "repository" if repo else "knowledge",
                "created_at": row["created_at"],
                "stats": q.stats(conn, pid),
                "repo": repo,
            }
        )
    items.sort(
        key=lambda p: (p["repo"] or {}).get("updated_at") or p["created_at"] or "", reverse=True
    )
    return {"projects": items, "default": default_project_id()}


def overview(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    ok, bad = verify_chain(conn)
    repo = _repo_row(conn, pid)
    current = [] if repo else q.current_facts(conn, pid, include_contested=True)
    return {
        "project": pid,
        "kind": "repository" if repo else "knowledge",
        "stats": q.stats(conn, pid),
        "chain_verified": ok,
        "chain_bad_seq": bad,
        "repo": repo,
        "current_facts": current[:60],
        "open_conflicts": [
            {
                "conflict_id": c["conflict_id"],
                "subject_label": c["subject_label"],
                "predicate_label": c["predicate_label"],
                "members": [m["object_label"] for m in c["members"]],
                "opened_at": c["opened_at"],
                "severity": c["severity"],
            }
            for c in q.list_conflicts(conn, pid, status="open")
        ],
        "recent_events": [
            {k: e[k] for k in ("seq", "event_type", "actor", "recorded_at", "aggregate_id")}
            for e in q.recent_events(conn, pid, limit=10)
        ],
        "recent_ingestions": q.recent_ingestions(conn, pid, limit=8),
    }


def seed(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = str(body.get("project") or default_project_id())
    if _bool(body.get("reset")):
        conn.close()
        path = _db_file()
        reset_database(path)
        init_db(path, project=pid)
        fresh = connect(path)
        try:
            summary = seed_demo(fresh, pid)
        finally:
            fresh.close()
        return {"reset": True, "summary": summary}
    conn.close()
    return {"reset": False, "summary": seed_atlas(_db_file(), pid, reset=False)}


# ---------------------------------------------------------------------------
# Facts, provenance, time
# ---------------------------------------------------------------------------


def facts(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    view = _qp(request, "view", "current")
    env = _qp(request, "env")
    subject = _qp(request, "subject")
    as_of = _qp(request, "as_of")
    as_known = _qp(request, "as_known")
    limit = _int(_qp(request, "limit"), 300, 1, 2000)
    if as_known:
        rows = q.as_known_facts(conn, pid, as_known=as_known, as_of=as_of, subject=subject, env=env)
    elif as_of:
        rows = q.as_of_facts(conn, pid, as_of=as_of, subject=subject, env=env)
    elif view == "history":
        rows = q.list_facts(conn, pid, HISTORICAL, subject, None, env)
    elif view == "all":
        rows = q.list_facts(conn, pid, None, subject, None, env)
    else:
        rows = q.current_facts(conn, pid, subject=subject, env=env)
    return {"facts": rows[:limit], "total": len(rows)}


def fact_provenance(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> Any:
    fid = request.path_params["fact_id"]
    prov = q.fact_provenance(conn, fid)
    if not prov:
        raise ApiError("That fact doesn't exist in this workspace.", 404)
    return prov


def entity_provenance(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> Any:
    eid = request.path_params["entity_id"]
    data = q.entity_provenance(conn, _project(request), eid)
    if not data:
        raise ApiError("That entity doesn't exist in this workspace.", 404)
    for key in ("facts", "current_facts", "historical_facts"):
        if isinstance(data.get(key), list):
            data[key] = data[key][:150]
    if isinstance(data.get("events"), list):
        data["events"] = data["events"][:60]
    return data


def timeline(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    axis = "transaction" if _qp(request, "axis") == "transaction" else "valid"
    rows = q.timeline(
        conn, pid, entity=_qp(request, "entity"), start=_qp(request, "start"), end=_qp(request, "end"), axis=axis
    )
    limit = _int(_qp(request, "limit"), 400, 1, 3000)
    return {"axis": axis, "facts": rows[:limit], "total": len(rows)}


def snapshot(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    on = _qp(request, "date")
    if not on:
        raise ApiError("Pick a date to compare.")
    subject = _qp(request, "subject")
    return {
        "date": on,
        "as_of": q.as_of_facts(conn, pid, as_of=on, subject=subject),
        "as_known": q.as_known_facts(conn, pid, as_known=on, subject=subject),
    }


def events(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    ok, bad = verify_chain(conn)
    return {
        "chain_verified": ok,
        "chain_bad_seq": bad,
        "events": q.recent_events(conn, pid, limit=_int(_qp(request, "limit"), 80, 1, 500)),
    }


# ---------------------------------------------------------------------------
# Conflicts
# ---------------------------------------------------------------------------


def conflicts(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    status = _qp(request, "status", "open")
    rows = q.list_conflicts(conn, pid, status=None if status == "all" else (None if status == "closed" else status))
    if status == "closed":
        rows = [c for c in rows if c["status"] != "open"]
    return {"conflicts": rows}


def conflict_resolve(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    cid = request.path_params["conflict_id"]
    winner = body.get("winner_fact_id")
    if not winner:
        raise ApiError("Choose the claim to keep.")
    result = resolve_conflict(
        conn,
        cid,
        winner,
        method="human",
        rationale=(body.get("rationale") or "").strip() or "Human review in the MemoryMesh web app.",
        actor="human:reviewer",
    )
    return result.model_dump(mode="json")


def conflict_defer(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    cid = request.path_params["conflict_id"]
    return keep_conflict_unresolved(
        conn,
        cid,
        rationale=(body.get("rationale") or "").strip() or "Kept open for further review.",
        actor="human:reviewer",
    )


# ---------------------------------------------------------------------------
# Knowledge ingestion
# ---------------------------------------------------------------------------


def claim(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request, body)
    payload = dict(body.get("claim") or {})
    evidence = payload.pop("evidence", None) or []
    candidate = CandidateFact(**payload, evidence=[EvidenceIn(**ev) for ev in evidence])
    return record_fact(conn, pid, candidate).model_dump(mode="json")


def extract(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request, body)
    text = (body.get("text") or "").strip()
    if not text:
        raise ApiError("Paste some text to extract claims from.")
    default_date = body.get("default_date") or date.today().isoformat()
    source = (body.get("source_uri") or "").strip() or None
    provider = "rules"
    note = None
    if _bool(body.get("use_gemini")) and gemini_available():
        try:
            candidates = extract_with_gemini(text, default_date=default_date, default_source_uri=source)
            provider = "gemini"
        except Exception as exc:
            note = f"Gemini was unavailable ({redact_secrets(str(exc))[:120]}). Used local rules."
            candidates = extract_rule_based(text, default_date=default_date, default_source_uri=source)
    else:
        candidates = extract_rule_based(text, default_date=default_date, default_source_uri=source)
    out: dict[str, Any] = {
        "provider": provider,
        "note": note,
        "candidates": [c.model_dump(mode="json") for c in candidates],
    }
    if _bool(body.get("record")):
        out["results"] = [record_fact(conn, pid, c).model_dump(mode="json") for c in candidates]
    return out


def graphify_import(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request, body)
    data = body.get("data")
    if data is None:
        if not _bool(body.get("sample")):
            raise ApiError("Upload a graph.json file or use the bundled sample.")
        data = json.loads(GRAPHIFY_SAMPLE.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ApiError("That file isn't a Graphify graph.json object.")
    summary = import_graphify(conn, data, project_id=pid, default_date=body.get("default_date"))
    summary.pop("results", None)
    return summary


def predicates(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "predicates": [
            {"name": name, "cardinality": cfg.get("cardinality"), "description": cfg.get("description")}
            for name, cfg in sorted(all_predicates().items())
        ]
    }


def ingestions(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    return {"ingestions": q.recent_ingestions(conn, _project(request), limit=_int(_qp(request, "limit"), 40, 1, 200))}


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------


def _graph_args(request: Request) -> dict[str, Any]:
    mode = _qp(request, "mode", "current")
    on = _qp(request, "date")
    status = _qp(request, "status", "current")
    if status not in GRAPH_STATUS_FILTERS:
        status = "current"
    types = [t for t in (_qp(request, "types") or "").split(",") if t]
    preds = [t for t in (_qp(request, "predicates") or "").split(",") if t]
    max_nodes = _int(_qp(request, "max_nodes"), 160, 10, 600)
    return {
        "max_nodes": max_nodes,
        "max_edges": max_nodes * 2,
        "focus_entity_id": _qp(request, "focus"),
        "hops": _int(_qp(request, "hops"), 2, 1, 4),
        "entity_types": types or None,
        "predicates": preds or None,
        "path_prefix": _qp(request, "path"),
        "status_filter": status,
        "as_of": on if mode == "as_of" else None,
        "as_known": on if mode == "as_known" else None,
        "include_contested": _bool(_qp(request, "contested"), True),
        "env": _qp(request, "env"),
    }


def graph_view(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    args = _graph_args(request)
    if args["status_filter"] != "current" and (args["as_of"] or args["as_known"]):
        args["status_filter"] = "current"
    sub = project_subgraph(conn, pid, **args)
    cy = to_cytoscape(sub["graph"])
    type_rows = conn.execute(
        "SELECT entity_type, COUNT(*) n FROM entities WHERE project_id=? AND status='active' "
        "GROUP BY entity_type ORDER BY n DESC",
        (pid,),
    ).fetchall()
    pred_rows = conn.execute(
        "SELECT predicate, COUNT(*) n FROM facts WHERE project_id=? GROUP BY predicate ORDER BY n DESC",
        (pid,),
    ).fetchall()
    return {
        **cy,
        "total_nodes": sub["total_nodes"],
        "total_edges": sub["total_edges"],
        "truncated": sub["truncated"],
        "entity_types": [{"type": r["entity_type"], "count": r["n"]} for r in type_rows],
        "predicates": [{"predicate": r["predicate"], "count": r["n"]} for r in pred_rows],
    }


def graph_export(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> Response:
    pid = _project(request)
    args = _graph_args(request)
    args["max_nodes"] = 5000
    args["max_edges"] = 20000
    sub = project_subgraph(conn, pid, **args)
    meta = {
        "project_id": pid,
        "exported_by": f"MemoryMesh {__version__}",
        "status_filter": args["status_filter"],
        "as_of": args["as_of"],
        "as_known": args["as_known"],
        "event_watermark": q.stats(conn, pid).get("last_event_seq"),
    }
    payload = graphify_payload(sub["graph"], meta)
    name = pid.replace(":", "_").replace("/", "_")
    return Response(
        json.dumps(payload, default=str, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}-graph.json"'},
    )


def entity_search(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    term = _qp(request, "q", "") or ""
    if not term:
        return {"entities": []}
    rows = conn.execute(
        "SELECT e.entity_id, e.label, e.entity_type, "
        "(SELECT COUNT(*) FROM facts f WHERE f.project_id=e.project_id AND "
        " (f.subject_id=e.entity_id OR f.object_entity_id=e.entity_id)) AS degree "
        "FROM entities e WHERE e.project_id=? AND e.status='active' AND e.label LIKE ? "
        "ORDER BY (lower(e.label)=lower(?)) DESC, degree DESC, length(e.label) LIMIT 12",
        (pid, f"%{term}%", term),
    ).fetchall()
    return {"entities": [dict(r) for r in rows]}


# ---------------------------------------------------------------------------
# Ask, impact, compare
# ---------------------------------------------------------------------------


def ask(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request, body)
    question = (body.get("question") or "").strip()
    if not question:
        raise ApiError("Type a question first.")
    as_of = body.get("as_of") or None
    as_known = body.get("as_known") or None
    if _is_repo(conn, pid):
        res = ask_repository(conn, pid, question, as_of=as_of, as_known=as_known, use_ai=_bool(body.get("use_ai"), True))
        res["kind"] = "repository"
        return res
    res = q.search(
        conn,
        pid,
        question,
        as_of=as_of,
        as_known=as_known,
        scope=body.get("scope") or None,
        include_contested=_bool(body.get("contested"), True),
    )
    res["kind"] = "knowledge"
    res["insufficient_evidence"] = not res.get("facts")
    return res


def impact(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request, body)
    target = (body.get("target") or "").strip()
    if not target:
        raise ApiError("Name a file, class or function to trace.")
    return analyze_impact(conn, pid, target, max_depth=_int(body.get("depth"), 3, 1, 5))


def snapshots(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    return {"snapshots": list_repo_snapshots(conn, _project(request))}


def compare(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request, body)
    res = compare_snapshots(conn, pid, body.get("a") or None, body.get("b") or None, module_filter=body.get("module") or None)
    for key in ("added", "expired"):
        if isinstance(res.get(key), list):
            res[f"{key}_total"] = len(res[key])
            res[key] = res[key][:200]
    return res


# ---------------------------------------------------------------------------
# Repository explorer
# ---------------------------------------------------------------------------


def repo_files(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    rows = conn.execute(
        "SELECT file_path, language, file_kind, size_bytes, symbol_count, commit_sha, updated_at "
        "FROM repo_file_cache WHERE project_id=? AND status='active' ORDER BY file_path",
        (pid,),
    ).fetchall()
    files = [dict(r) for r in rows]
    langs: dict[str, dict[str, int]] = {}
    for f in files:
        lang = f["language"] or "other"
        slot = langs.setdefault(lang, {"files": 0, "bytes": 0, "symbols": 0})
        slot["files"] += 1
        slot["bytes"] += int(f["size_bytes"] or 0)
        slot["symbols"] += int(f["symbol_count"] or 0)
    hubs = conn.execute(
        "SELECT oe.entity_id, oe.label, oe.entity_type, COUNT(*) AS inbound "
        "FROM facts f JOIN entities oe ON oe.entity_id=f.object_entity_id "
        "WHERE f.project_id=? AND f.status IN ('asserted','confirmed','contested') "
        "AND oe.entity_type IN ('module','file','class','interface','package') "
        "GROUP BY oe.entity_id ORDER BY inbound DESC LIMIT 12",
        (pid,),
    ).fetchall()
    return {
        "files": files,
        "languages": [{"language": k, **v} for k, v in sorted(langs.items(), key=lambda kv: -kv[1]["files"])],
        "key_modules": [dict(r) for r in hubs],
    }


def repo_source(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    path = _qp(request, "path")
    if not path:
        raise ApiError("Choose a file to open.")
    meta = conn.execute(
        "SELECT file_path, language, file_kind, size_bytes, symbol_count, commit_sha FROM repo_file_cache "
        "WHERE project_id=? AND file_path=?",
        (pid, path),
    ).fetchone()
    if not meta:
        raise ApiError("That file isn't in the latest snapshot.", 404)
    chunks = conn.execute(
        "SELECT start_line, end_line, symbol_name, chunk_kind, text FROM code_chunks "
        "WHERE project_id=? AND file_path=? ORDER BY start_line, end_line DESC",
        (pid, path),
    ).fetchall()
    lines: dict[int, str] = {}
    symbols = []
    for ch in chunks:
        for offset, line in enumerate((ch["text"] or "").split("\n")):
            n = int(ch["start_line"]) + offset
            if n > int(ch["end_line"]):
                break
            lines.setdefault(n, line)
        if ch["symbol_name"]:
            symbols.append(
                {"name": ch["symbol_name"], "start_line": ch["start_line"], "end_line": ch["end_line"], "kind": ch["chunk_kind"]}
            )
    max_line = max(lines) if lines else 0
    ordered = [{"n": n, "text": lines.get(n)} for n in range(1, max_line + 1)]
    return {
        "file": dict(meta),
        "lines": ordered[:6000],
        "covered_lines": len(lines),
        "symbols": symbols,
    }


def repo_search(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    pid = _project(request)
    term = (_qp(request, "q") or "").strip()
    if not term:
        return {"results": []}
    tokens = [t for t in "".join(c if c.isalnum() or c == "_" else " " for c in term).split() if t]
    if not tokens:
        return {"results": []}
    fts = " OR ".join(f'"{t}"' for t in tokens)
    try:
        rows = conn.execute(
            "SELECT c.file_path, c.start_line, c.end_line, c.symbol_name, c.chunk_kind, "
            "snippet(code_chunks_fts, 4, '[[', ']]', ' … ', 14) AS snip, bm25(code_chunks_fts) AS rank "
            "FROM code_chunks_fts JOIN code_chunks c ON c.chunk_id=code_chunks_fts.chunk_id "
            "WHERE code_chunks_fts MATCH ? AND code_chunks_fts.project_id=? ORDER BY rank LIMIT 30",
            (fts, pid),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    return {"results": [dict(r) for r in rows]}


# ---------------------------------------------------------------------------
# Repository connection & background ingestion
# ---------------------------------------------------------------------------


def _github_commits(owner: str, repo: str, branch: str | None, token: str | None) -> list[dict[str, str]]:
    params = {"per_page": "20"}
    if branch:
        params["sha"] = branch
    url = f"https://api.github.com/repos/{owner}/{repo}/commits?{urllib.parse.urlencode(params)}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "MemoryMesh"}
    tok = (token or os.environ.get("GITHUB_TOKEN") or "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=12) as resp:  # noqa: S310 - fixed https host
        data = json.loads(resp.read().decode("utf-8"))
    out = []
    for item in data if isinstance(data, list) else []:
        commit = item.get("commit") or {}
        out.append(
            {
                "sha": item.get("sha", ""),
                "message": (commit.get("message") or "").splitlines()[0][:140],
                "author": (commit.get("author") or {}).get("name") or "",
                "date": (commit.get("author") or {}).get("date") or "",
            }
        )
    return out


def repo_metadata(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    source = (body.get("source") or "").strip()
    token = (body.get("token") or "").strip() or None
    spec = parse_repo_source(source)
    commits: list[dict[str, str]] = []
    commit_note = None
    if spec.source_kind == "github" and spec.owner and spec.repo_name:
        meta = fetch_github_metadata(spec.owner, spec.repo_name, token=token)
        try:
            commits = _github_commits(spec.owner, spec.repo_name, body.get("branch") or meta.get("default_branch"), token)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            commit_note = f"Couldn't list recent commits ({redact_secrets(str(exc))[:100]}). You can still paste a SHA."
    else:
        meta = {"full_name": spec.slug, "default_branch": None, "branches": [], "description": None}
        try:
            commits = list_commit_history(spec.local_path, limit=20)  # type: ignore[arg-type]
        except Exception as exc:  # local folder may not be a git repo
            commit_note = f"Couldn't read git history here ({redact_secrets(str(exc))[:100]})."
    existing = _repo_row(conn, spec.project_id)
    return {
        "source_kind": spec.source_kind,
        "slug": spec.slug,
        "project_id": spec.project_id,
        "metadata": meta,
        "commits": commits,
        "commit_note": commit_note,
        "already_ingested": bool(existing),
        "latest_snapshot": (existing or {}).get("latest_snapshot"),
    }


_JOBS: dict[str, dict[str, Any]] = {}
_JOB_LOCK = threading.Lock()


def _run_ingest_job(job_id: str, params: dict[str, Any], token: str | None) -> None:
    job = _JOBS[job_id]

    def progress(stage: str, message: str, pct: float) -> None:
        with _JOB_LOCK:
            job["stage"] = stage
            job["message"] = redact_secrets(message)
            job["progress"] = max(0.0, min(1.0, float(pct)))
            job["log"].append({"stage": stage, "message": redact_secrets(message), "at": time.time()})

    conn = connect(_db_file())
    try:
        cfg = PreprocessConfig(
            max_files=params["max_files"],
            max_file_bytes=params["max_kb"] * 1024,
            include_paths=tuple(params["include_paths"]),
            include_tests=params["include_tests"],
        )
        result = ingest_repository(
            conn,
            params["source"],
            branch=params["branch"],
            commit_sha=params["commit_sha"],
            token=token,
            config=cfg,
            use_api_embeddings=params["use_api_embeddings"],
            progress_cb=progress,
        )
        with _JOB_LOCK:
            job["status"] = "completed"
            job["progress"] = 1.0
            job["result"] = result
    except Exception as exc:
        with _JOB_LOCK:
            job["status"] = "failed"
            job["error"] = redact_secrets(str(exc)) or type(exc).__name__
    finally:
        conn.close()
        with _JOB_LOCK:
            job["finished_at"] = time.time()


def repo_ingest(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    source = (body.get("source") or "").strip()
    spec = parse_repo_source(source, branch=body.get("branch") or None, commit_sha=body.get("commit_sha") or None)
    with _JOB_LOCK:
        running = [j for j in _JOBS.values() if j["status"] == "running"]
        if running:
            raise ApiError(f"Already mapping {running[0]['slug']}. Wait for it to finish.", 409)
        job_id = uuid.uuid4().hex[:12]
        _JOBS[job_id] = {
            "job_id": job_id,
            "slug": spec.slug,
            "project_id": spec.project_id,
            "status": "running",
            "stage": "queued",
            "message": "Queued",
            "progress": 0.0,
            "log": [],
            "started_at": time.time(),
            "finished_at": None,
            "result": None,
            "error": None,
        }
    params = {
        "source": source,
        "branch": (body.get("branch") or "").strip() or None,
        "commit_sha": (body.get("commit_sha") or "").strip() or None,
        "max_files": _int(body.get("max_files"), 600, 10, 10000),
        "max_kb": _int(body.get("max_kb"), 512, 16, 4096),
        "include_paths": [p.strip() for p in str(body.get("include_paths") or "").split(",") if p.strip()],
        "include_tests": _bool(body.get("include_tests"), True),
        "use_api_embeddings": _bool(body.get("use_api_embeddings")),
    }
    token = (body.get("token") or "").strip() or None
    threading.Thread(target=_run_ingest_job, args=(job_id, params, token), daemon=True).start()
    return {"job_id": job_id, "project_id": spec.project_id, "slug": spec.slug}


def job_status(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    job_id = request.path_params["job_id"]
    with _JOB_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            raise ApiError("That job isn't running on this server.", 404)
        snap = json.loads(json.dumps(job, default=str))
    snap["elapsed_sec"] = round((job.get("finished_at") or time.time()) - job["started_at"], 1)
    return snap


def jobs_list(conn: sqlite3.Connection, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    with _JOB_LOCK:
        items = [
            {k: j[k] for k in ("job_id", "slug", "project_id", "status", "stage", "progress", "message")}
            for j in _JOBS.values()
        ]
    return {"jobs": items}


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


async def spa(request: Request) -> Response:
    index = WEB_DIST / "index.html"
    rel = request.path_params.get("path", "")
    candidate = (WEB_DIST / rel).resolve()
    if rel and candidate.is_file() and WEB_DIST.resolve() in candidate.parents:
        return FileResponse(candidate)
    if index.exists():
        return FileResponse(index)
    return JSONResponse(
        {"error": "The web app isn't built yet. Run: cd web; npm install; npm run build"}, status_code=503
    )


def build_app(demo: bool | None = None) -> Starlette:
    demo = DEMO if demo is None else demo
    if demo:
        prepare_demo_database()
    api = [
        Route("/health", endpoint(health)),
        Route("/projects", endpoint(projects)),
        Route("/overview", endpoint(overview)),
        Route("/demo/seed", endpoint(seed), methods=["POST"]),
        Route("/facts", endpoint(facts)),
        Route("/facts/{fact_id}/provenance", endpoint(fact_provenance)),
        Route("/entities/{entity_id}/provenance", endpoint(entity_provenance)),
        Route("/entities/search", endpoint(entity_search)),
        Route("/timeline", endpoint(timeline)),
        Route("/snapshot", endpoint(snapshot)),
        Route("/events", endpoint(events)),
        Route("/conflicts", endpoint(conflicts)),
        Route("/conflicts/{conflict_id}/resolve", endpoint(conflict_resolve), methods=["POST"]),
        Route("/conflicts/{conflict_id}/defer", endpoint(conflict_defer), methods=["POST"]),
        Route("/claims", endpoint(claim), methods=["POST"]),
        Route("/extract", endpoint(extract), methods=["POST"]),
        Route("/graphify/import", endpoint(graphify_import), methods=["POST"]),
        Route("/ingestions", endpoint(ingestions)),
        Route("/predicates", endpoint(predicates)),
        Route("/graph", endpoint(graph_view)),
        Route("/graph/export", endpoint(graph_export)),
        Route("/ask", endpoint(ask), methods=["POST"]),
        Route("/impact", endpoint(impact), methods=["POST"]),
        Route("/snapshots", endpoint(snapshots)),
        Route("/compare", endpoint(compare), methods=["POST"]),
        Route("/repo/files", endpoint(repo_files)),
        Route("/repo/source", endpoint(repo_source)),
        Route("/repo/search", endpoint(repo_search)),
        Route("/repo/metadata", endpoint(repo_metadata), methods=["POST"]),
        Route("/repo/ingest", endpoint(repo_ingest), methods=["POST"]),
        Route("/jobs", endpoint(jobs_list)),
        Route("/jobs/{job_id}", endpoint(job_status)),
    ]
    routes = [Mount("/api", routes=api)]
    if FONT_DIR.exists():
        routes.append(Mount("/fonts", app=StaticFiles(directory=FONT_DIR), name="fonts"))
    routes.append(Route("/{path:path}", spa))
    starlette = Starlette(routes=routes)
    return ReadOnlyDemoMiddleware(starlette) if demo else starlette  # type: ignore[return-value]


app = build_app()

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def main() -> None:
    import uvicorn

    host = os.environ.get("MEMORYMESH_HOST", "127.0.0.1")
    # MEMORYMESH_PORT for local use; PORT is what hosts such as Render provide.
    port = int(os.environ.get("MEMORYMESH_PORT") or os.environ.get("PORT") or "8000")
    if host not in LOOPBACK and not DEMO:
        raise SystemExit(
            f"Refusing to bind the writable app to {host}: it has no authentication. "
            f"Use 127.0.0.1, or set {DEMO_MODE_ENV}=read_only for the public demo."
        )
    uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=True)


if __name__ == "__main__":
    main()
