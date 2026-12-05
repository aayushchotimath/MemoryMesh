from __future__ import annotations

import io
import json
import subprocess
import urllib.error
from pathlib import Path

from memorymesh.ai import GeminiAIProvider
from memorymesh.db import connect, init_db
from memorymesh.events import verify_chain
from memorymesh.repo.ingestor import ingest_repository
from memorymesh.repo_query import analyze_impact, ask_repository, compare_snapshots


def _git(cwd: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def _create_sample_git_repo(repo_dir: Path) -> tuple[str, str]:
    repo_dir.mkdir(parents=True)
    _git(repo_dir, "init", "-q")
    _git(repo_dir, "config", "user.email", "eng@example.com")
    _git(repo_dir, "config", "user.name", "Engineer")

    (repo_dir / "pyproject.toml").write_text(
        '[project]\nname = "acme-auth"\ndependencies = ["httpx>=0.27", "pyjwt>=2.8"]\n',
        encoding="utf-8",
    )
    (repo_dir / "auth").mkdir()
    (repo_dir / "auth" / "login.py").write_text(
        "import os\n"
        "def verify_password(secret):\n"
        "    pepper = os.getenv('AUTH_PEPPER')\n"
        "    return bool(secret and pepper)\n\n"
        "def authenticate(user, secret):\n"
        "    return verify_password(secret)\n",
        encoding="utf-8",
    )
    (repo_dir / "tests").mkdir()
    (repo_dir / "tests" / "test_auth.py").write_text(
        "from auth import login\n"
        "def test_authenticate():\n"
        "    assert callable(login.authenticate)\n",
        encoding="utf-8",
    )
    (repo_dir / "README.md").write_text(
        "# Acme Auth\nHandles user sign-in via `auth/login.py::authenticate`.\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-q", "-m", "v1: initial auth login")
    sha1 = _git(repo_dir, "rev-parse", "HEAD")

    # Commit 2 modifies auth/login.py and adds auth/tokens.py
    (repo_dir / "auth" / "tokens.py").write_text(
        "import jwt\n"
        "def issue_token(user_id):\n"
        "    return jwt.encode({'sub': user_id}, 'k')\n",
        encoding="utf-8",
    )
    (repo_dir / "auth" / "login.py").write_text(
        "import os\n"
        "from auth.tokens import issue_token\n"
        "def verify_password(secret):\n"
        "    pepper = os.getenv('AUTH_PEPPER')\n"
        "    return bool(secret and pepper)\n\n"
        "def authenticate(user, secret):\n"
        "    if verify_password(secret):\n"
        "        return issue_token(user)\n"
        "    return None\n",
        encoding="utf-8",
    )
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-q", "-m", "v2: issue jwt token after authenticate")
    sha2 = _git(repo_dir, "rev-parse", "HEAD")
    return sha1, sha2


def test_incremental_bitemporal_ingest_impact_retrieval_and_compare(tmp_path):
    repo_dir = tmp_path / "acme-auth"
    sha1, sha2 = _create_sample_git_repo(repo_dir)
    db_file = tmp_path / "repo_m3.db"
    init_db(db_file, project="repo:acme-auth")
    conn = connect(db_file)
    try:
        # 1. Ingest commit 1
        r1 = ingest_repository(conn, str(repo_dir), project_id="repo:acme-auth", commit_sha=sha1)
        assert r1["commit_sha"] == sha1
        assert r1["status"] == "completed"
        assert r1["facts_written"] > 0
        assert r1["provenance_coverage_pct"] == 100.0
        assert r1["chain_verified"] is True

        # 2. Re-ingest unchanged commit 1 -> zero duplicate writes & all files skipped via cache
        ev_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        r1_dup = ingest_repository(conn, str(repo_dir), project_id="repo:acme-auth", commit_sha=sha1)
        assert r1_dup["unchanged_files_skipped"] == r1["files_selected"]
        assert r1_dup["facts_written"] == 0
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == ev_before

        # 3. Advance to commit 2 -> expires changed auth/login.py facts, adds auth/tokens.py
        r2 = ingest_repository(conn, str(repo_dir), project_id="repo:acme-auth", commit_sha=sha2)
        assert r2["commit_sha"] == sha2
        assert r2["facts_expired"] > 0
        assert r2["chain_verified"] is True

        # 4. Impact analysis on verify_password / auth/login.py
        impact = analyze_impact(conn, "repo:acme-auth", "verify_password")
        assert any("authenticate" in dep["label"] for dep in impact["dependents"])
        file_impact = analyze_impact(conn, "repo:acme-auth", "auth/login.py")
        assert any("env:AUTH_PEPPER" in cfg["label"] for cfg in file_impact["configs"])

        # 5. Snapshot comparison scoped to auth module
        diff = compare_snapshots(conn, "repo:acme-auth", commit_a=sha1, commit_b=sha2, module_filter="auth")
        assert diff["snapshot_a"]["commit_sha"] == sha1
        assert diff["snapshot_b"]["commit_sha"] == sha2
        assert "auth/login.py" in diff["modified_files"] or "auth/tokens.py" in diff["modified_files"]
        assert len(diff["expired"]) > 0
        assert len(diff["added"]) > 0

        # 6. Hybrid retrieval Q&A with exact path:line citations + insufficient evidence check
        ans = ask_repository(conn, "repo:acme-auth", "How does authenticate issue a token?", use_ai=False)
        assert ans["insufficient_evidence"] is False
        assert "auth/login.py" in ans["answer"]
        assert "L" in ans["answer"]

        miss = ask_repository(conn, "repo:acme-auth", "Where is the quantum_flux_capacitor defined?", use_ai=False)
        assert miss["insufficient_evidence"] is True
        assert "insufficient evidence" in miss["answer"].lower()
        assert verify_chain(conn) == (True, None)
    finally:
        conn.close()


def test_gemini_ai_provider_with_mock_and_rate_limit_fallback(monkeypatch):
    facts = [
        {
            "statement": "authenticate calls issue_token.",
            "status": "asserted",
            "confidence": 0.96,
            "citations": ["auth/login.py:L7-L10"],
        }
    ]
    chunks = [
        {
            "file_path": "auth/login.py",
            "start_line": 7,
            "end_line": 10,
            "symbol_name": "auth/login.py::authenticate",
            "text": "def authenticate(user, secret):\n    return issue_token(user)",
        }
    ]

    class _FakeResp:
        def __init__(self, body: str):
            self._buf = io.BytesIO(body.encode("utf-8"))

        def read(self):
            return self._buf.read()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=20: _FakeResp(
            json.dumps({"candidates": [{"content": {"parts": [{"text": "authenticate calls issue_token (`auth/login.py:L7-L10`)."}]}}]})
        ),
    )
    GeminiAIProvider._cache.clear()
    provider = GeminiAIProvider(api_key="fake-key", model="gemini-2.5-flash")
    ok = provider.answer_question("How does authenticate work?", facts, chunks)
    assert ok["used_llm"] is True
    assert "auth/login.py:L7-L10" in ok["answer"]

    # Simulate HTTP 429 rate limit on a new question -> graceful fallback to deterministic
    def _raise_429(req, timeout=20):
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", _raise_429)
    fallback = provider.answer_question("What else happens on login?", facts, chunks)
    assert fallback["used_llm"] is False
    assert "auth/login.py:L7-L10" in fallback["answer"]
