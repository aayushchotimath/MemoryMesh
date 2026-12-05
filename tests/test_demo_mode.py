"""Read-only public demo mode: writes are refused by the API and the database."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from memorymesh import api


def call(app, method: str, path: str, body: dict | None = None, headers: dict | None = None):
    """Minimal ASGI client (httpx isn't a dependency)."""

    raw = json.dumps(body).encode() if body is not None else b""
    hdrs = [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode())]
    hdrs += [(k.encode(), v.encode()) for k, v in (headers or {}).items()]
    path, _, query = path.partition("?")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
        "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": query.encode(),
        "root_path": "", "headers": hdrs, "client": ("test", 1), "server": ("test", 443),
    }
    sent = {"done": False}
    out: dict = {"status": None, "body": b""}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
        elif message["type"] == "http.response.body":
            out["body"] += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    try:
        return out["status"], json.loads(out["body"] or b"null")
    except json.JSONDecodeError:
        return out["status"], out["body"]


@pytest.fixture()
def demo_app(tmp_path, monkeypatch):
    db = tmp_path / "demo_public.db"
    monkeypatch.setenv("MEMORYMESH_DB", str(db))
    monkeypatch.delenv("MEMORYMESH_PROJECT", raising=False)
    monkeypatch.setattr(api, "DEMO", True)
    return api.build_app(demo=True), db


WRITES = [
    ("POST", "/api/demo/seed", {"reset": True}),
    ("POST", "/api/claims", {"project": "atlas", "claim": {}}),
    ("POST", "/api/extract", {"project": "atlas", "text": "We use Redis.", "record": True}),
    ("POST", "/api/graphify/import", {"project": "atlas", "sample": True}),
    ("POST", "/api/repo/metadata", {"source": "C:/"}),
    ("POST", "/api/repo/ingest", {"source": "pallets/itsdangerous"}),
    ("POST", "/api/conflicts/x/resolve", {"winner_fact_id": "x"}),
    ("POST", "/api/conflicts/x/defer", {"rationale": "x"}),
    ("PUT", "/api/claims", {}),
    ("DELETE", "/api/facts", None),
    ("PATCH", "/api/conflicts", {}),
    ("POST", "/api/claims/", {"project": "atlas", "claim": {}}),
    ("POST", "/app", {}),
]


@pytest.mark.parametrize("method,path,body", WRITES)
def test_demo_refuses_every_write(demo_app, method, path, body):
    app, _ = demo_app
    status, data = call(app, method, path, body)
    assert status == 403, (method, path, status, data)
    assert data["read_only"] is True


def test_demo_serves_atlas_reads(demo_app):
    app, db = demo_app
    status, health = call(app, "GET", "/api/health")
    assert status == 200 and health["read_only"] is True and health["chain_verified"] is True
    status, ov = call(app, "GET", "/api/overview?project=atlas")
    assert status == 200 and ov["stats"]["conflicts_open"] == 1
    status, graph = call(app, "GET", "/api/graph?project=atlas&mode=as_of&date=2026-10-05")
    assert status == 200 and {n["data"]["label"] for n in graph["nodes"]} == {"backend", "Python 3.10"}
    status, tl = call(app, "GET", "/api/timeline?project=atlas")
    assert status == 200
    status, conf = call(app, "GET", "/api/conflicts?project=atlas")
    assert status == 200 and len(conf["conflicts"]) == 1
    status, ans = call(app, "POST", "/api/ask", {"project": "atlas", "question": "What Python version does the production backend use?"})
    assert status == 200 and ans["facts"]
    assert db.exists() and not Path(str(db) + "-wal").exists()


def test_demo_database_connection_is_read_only(demo_app):
    conn = api._conn()
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM facts")
    finally:
        conn.close()


def test_demo_rejects_large_or_chunked_bodies(demo_app):
    app, _ = demo_app
    big = {"project": "atlas", "question": "x" * (api.DEMO_MAX_BODY + 10)}
    assert call(app, "POST", "/api/ask", big)[0] == 413
    assert call(app, "POST", "/api/ask", {"question": "x"}, {"transfer-encoding": "chunked"})[0] == 413


def test_demo_reseeds_fresh_on_start(demo_app):
    _, db = demo_app
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM events")  # simulate leftover/tampered data
    conn.commit()
    conn.close()
    app = api.build_app(demo=True)
    status, health = call(app, "GET", "/api/health")
    assert status == 200 and health["chain_verified"] is True
    assert call(app, "GET", "/api/overview?project=atlas")[1]["stats"]["events"] == 18


@pytest.mark.parametrize("value", ["true", "1", "readonly", "off", "write"])
def test_demo_mode_fails_closed_on_bad_setting(monkeypatch, value):
    monkeypatch.setenv(api.DEMO_MODE_ENV, value)
    with pytest.raises(RuntimeError, match="read_only"):
        api.demo_mode()


def test_hosted_without_demo_setting_refuses_to_start(monkeypatch):
    monkeypatch.delenv(api.DEMO_MODE_ENV, raising=False)
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(RuntimeError, match="read_only"):
        api.demo_mode()


def test_local_default_is_writable(monkeypatch):
    monkeypatch.delenv(api.DEMO_MODE_ENV, raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    assert api.demo_mode() is False
    monkeypatch.setenv(api.DEMO_MODE_ENV, " READ_ONLY ")
    assert api.demo_mode() is True


def test_demo_fails_closed_without_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORYMESH_DB", str(tmp_path / "x.db"))
    monkeypatch.setattr(api, "ATLAS_JSONL", tmp_path / "missing.jsonl")
    with pytest.raises(RuntimeError, match="seed data not found"):
        api.prepare_demo_database()


def test_writable_app_refuses_public_bind(monkeypatch):
    monkeypatch.setattr(api, "DEMO", False)
    monkeypatch.setenv("MEMORYMESH_HOST", "0.0.0.0")
    with pytest.raises(SystemExit, match="Refusing to bind"):
        api.main()
