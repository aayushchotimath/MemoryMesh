from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_stress_module():
    script_path = ROOT / "scripts" / "stress_test_github_repos.py"
    spec = importlib.util.spec_from_file_location("stress_test_github_repos", script_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["stress_test_github_repos"] = module
    spec.loader.exec_module(module)
    return module


def test_repo_ast_and_lifecycle_pipeline_offline(tmp_path):
    mod = _load_stress_module()
    repo_dir = tmp_path / "sample_repo"
    pkg_dir = repo_dir / "sample_pkg"
    pkg_dir.mkdir(parents=True)

    (repo_dir / "pyproject.toml").write_text(
        '[project]\nname = "sample-pkg"\nrequires-python = ">=3.12"\n'
        'dependencies = ["httpx>=0.27", "pydantic>=2.8", "click>=8.1"]\n',
        encoding="utf-8",
    )
    (repo_dir / "README.md").write_text(
        "# sample-pkg\nLightweight async client for engineering telemetry.\n",
        encoding="utf-8",
    )
    (pkg_dir / "__init__.py").write_text("from .client import fetch_data\n", encoding="utf-8")
    (pkg_dir / "client.py").write_text(
        "import json\nfrom urllib.parse import urlparse\n\n"
        "def build_url(endpoint: str) -> str:\n    return urlparse(endpoint).geturl()\n\n"
        "def fetch_data(endpoint: str) -> dict:\n    url = build_url(endpoint)\n    return json.loads('{}')\n",
        encoding="utf-8",
    )

    db_file = tmp_path / "repo_test.db"
    summary = mod.analyze_repo_into_memorymesh(repo_dir, "acme/sample-pkg", db_file)

    assert summary["service"] == "sample-pkg"
    assert summary["requires_python"] == "Python >=3.12"
    assert summary["dependencies_ingested"] == 3
    assert summary["ast_links_imported"] >= 3
    assert summary["duplicate_reimport_skipped"] == summary["ast_links_imported"]
    assert summary["rule_extracted_claims"] >= 1
    assert summary["facts_historical"] >= 2
    assert summary["chain_verified"] is True


def test_rule_extractor_supports_arbitrary_repo_names_and_inline_source():
    from memorymesh.extract import extract_rule_based

    text = (
        "2026-10-01: Production httpx uses Python 3.10. Source: docs/adr/ADR-001.md\n"
        "2026-10-12: Staging PyJWT migrated to Python 3.13. Source: github://jpadilla/pyjwt/pull/999"
    )
    claims = extract_rule_based(text, default_date="2026-10-01")
    assert len(claims) == 2
    assert claims[0].subject == "httpx"
    assert claims[0].object == "Python 3.10"
    assert claims[0].evidence[0].source_uri == "docs/adr/ADR-001.md"
    assert claims[1].subject == "PyJWT"
    assert claims[1].object == "Python 3.13"
    assert claims[1].scope == {"env": "staging"}
    assert claims[1].change == "supersede"
    assert claims[1].evidence[0].source_uri == "github://jpadilla/pyjwt/pull/999"

