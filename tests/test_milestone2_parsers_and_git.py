from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from memorymesh.repo.docs_config import analyze_manifest_or_config, analyze_markdown_doc
from memorymesh.repo.git_connector import (
    diff_commits,
    parse_repo_source,
    prepare_repository,
    redact_secrets,
)
from memorymesh.repo.parsers import default_registry
from memorymesh.repo.preprocess import PreprocessConfig, preprocess_repository


def test_parse_repo_source_and_secret_redaction(tmp_path):
    gh = parse_repo_source("https://github.com/django/django/tree/stable/5.1.x")
    assert gh.source_kind == "github"
    assert gh.owner == "django"
    assert gh.repo_name == "django"
    assert gh.branch == "stable/5.1.x"
    assert gh.url == "https://github.com/django/django.git"
    assert gh.project_id == "repo:django/django"

    short = parse_repo_source("encode/httpx")
    assert short.slug == "encode/httpx"

    local = parse_repo_source(str(tmp_path))
    assert local.source_kind == "local"

    with pytest.raises(ValueError):
        parse_repo_source("http://gitlab.com/a/b")

    scrubbed = redact_secrets(
        "Failed cloning https://user:ghp_secretToken1234567890@github.com/a/b Bearer abc1234567890 AIzaSyDummyKey12345678901234"
    )
    assert "ghp_secretToken" not in scrubbed
    assert "abc1234567890" not in scrubbed
    assert "AIzaSyDummyKey" not in scrubbed


def test_preprocess_filters_gitignore_binaries_and_sizes(tmp_path):
    (tmp_path / ".gitignore").write_text("ignored_dir/\n*.log\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[core]", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "dep.js").write_text("console.log(1);", encoding="utf-8")
    (tmp_path / "ignored_dir").mkdir()
    (tmp_path / "ignored_dir" / "secret.py").write_text("x = 1", encoding="utf-8")
    (tmp_path / "debug.log").write_text("trace", encoding="utf-8")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    (tmp_path / "huge.py").write_text("x = 1\n" * 5000, encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")

    res = preprocess_repository(tmp_path, PreprocessConfig(max_files=50, max_file_bytes=2000))
    selected_paths = {e.rel_path for e in res.files_selected}
    assert selected_paths == {"pyproject.toml", "src/app.py"}
    assert res.skipped_reasons.get("excluded_dir", 0) >= 2
    assert res.skipped_reasons.get("gitignore", 0) >= 2
    assert res.skipped_reasons.get("binary", 0) >= 1
    assert res.skipped_reasons.get("oversize", 0) >= 1


def test_multilang_parsers_extract_symbols_calls_inheritance_and_tests():
    reg = default_registry()

    py_src = (
        "import os\n"
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n"
        "class BaseService:\n"
        "    def audit(self):\n"
        "        return os.getenv('AUDIT_MODE')\n"
        "class AuthService(BaseService):\n"
        "    @router.post('/login')\n"
        "    def login(self, user):\n"
        "        self.audit()\n"
        "        return verify(user)\n"
    )
    py_res = reg.get("python").parse("auth/service.py", py_src, "python")
    py_preds = {(r.predicate, r.source_label, r.target_label, r.tier) for r in py_res.relations}
    assert ("imports", "auth/service.py", "fastapi", "EXTRACTED") in py_preds
    assert ("inherits", "auth/service.py::AuthService", "BaseService", "EXTRACTED") in py_preds
    assert ("defines", "auth/service.py::AuthService", "auth/service.py::AuthService.login", "EXTRACTED") in py_preds
    assert ("calls", "auth/service.py::AuthService.login", "auth/service.py::AuthService.audit", "INFERRED") in py_preds or (
        "calls", "auth/service.py::AuthService.login", "auth/service.py::AuthService.audit", "EXTRACTED"
    ) in py_preds
    assert any(r.predicate == "defines" and r.target_type == "api_endpoint" and "POST /login" in r.target_label for r in py_res.relations)
    assert any(r.predicate == "configured_by" and r.target_label == "env:AUDIT_MODE" for r in py_res.relations)

    py_test = reg.get("python").parse("tests/test_auth.py", "from auth import service\ndef test_ok():\n    assert True\n", "python")
    assert any(r.predicate == "tested_by" and r.target_label == "tests/test_auth.py" for r in py_test.relations)

    ts_src = (
        "import { BaseController } from './base';\n"
        "export class UserController extends BaseController implements Disposable {\n"
        "  handleLogin() {\n"
        "    return validateToken();\n"
        "  }\n"
        "}\n"
        "app.get('/users', handler);\n"
    )
    ts_res = reg.get("typescript").parse("src/userController.ts", ts_src, "typescript")
    assert any(r.predicate == "imports" and r.target_label == "./base" for r in ts_res.relations)
    assert any(r.predicate == "inherits" and r.target_label == "BaseController" for r in ts_res.relations)
    assert any(r.predicate == "implements" and r.target_label == "Disposable" for r in ts_res.relations)
    assert any(r.predicate == "calls" and r.target_label == "validateToken" for r in ts_res.relations)
    assert any(r.predicate == "defines" and r.target_label == "GET /users" for r in ts_res.relations)

    go_src = (
        'package server\n'
        'import (\n  "net/http"\n  "repo/pkg/auth"\n)\n'
        'type AuthHandler struct {\n  BaseHandler\n}\n'
        'func (h *AuthHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {\n'
        '  validateSession()\n'
        '}\n'
    )
    go_res = reg.get("go").parse("pkg/server/handler.go", go_src, "go")
    assert any(r.predicate == "imports" and r.target_label == "repo/pkg/auth" for r in go_res.relations)
    assert any(r.predicate == "inherits" and r.target_label == "BaseHandler" for r in go_res.relations)
    assert any(r.predicate == "calls" and r.target_label == "validateSession" for r in go_res.relations)

    java_src = (
        "package com.acme.api;\n"
        "import com.acme.core.BaseApi;\n"
        "public class OrderController extends BaseApi implements HealthCheck {\n"
        '  @GetMapping("/orders")\n'
        "  public List getOrders() {\n"
        "    return loadOrders();\n"
        "  }\n"
        "}\n"
    )
    java_res = reg.get("java").parse("src/OrderController.java", java_src, "java")
    assert any(r.predicate == "imports" and r.target_label == "com.acme.core.BaseApi" for r in java_res.relations)
    assert any(r.predicate == "inherits" and r.target_label == "BaseApi" for r in java_res.relations)
    assert any(r.predicate == "implements" and r.target_label == "HealthCheck" for r in java_res.relations)
    assert any(r.predicate == "defines" and r.target_label == "GET /orders" for r in java_res.relations)


def test_docs_and_config_analyzers_and_git_diff(tmp_path):
    pkg = analyze_manifest_or_config(
        "pyproject.toml",
        '[project]\nname = "svc"\ndependencies = ["httpx>=0.27", "pydantic>=2"]\n',
        "repo",
    )
    deps = {r.target_label for r in pkg.relations if r.predicate == "depends_on"}
    assert deps == {"httpx", "pydantic"}

    dc = analyze_manifest_or_config(
        "docker-compose.yml",
        "services:\n  api:\n    image: python:3.12\n",
        "repo",
    )
    assert any(r.predicate == "configured_by" and r.source_label == "api" for r in dc.relations)

    doc = analyze_markdown_doc(
        "README.md",
        "# Architecture\nSee `AuthService` in `auth/service.py`.\n",
        {"AuthService": ("auth/service.py::AuthService", "class")},
    )
    assert any(r.predicate == "documented_by" for r in doc.relations)
    assert not any(r.predicate == "calls" for r in doc.relations)

    # Local git repo checkout & commit diff
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    sha1 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "b.py").write_text("y = 3\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "second"], cwd=repo, check=True)
    sha2 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

    co = prepare_repository(str(repo))
    assert co.commit_sha == sha2
    diffs = diff_commits(repo, sha1, sha2)
    assert {"status": "M", "path": "a.py"} in diffs
    assert {"status": "A", "path": "b.py"} in diffs
