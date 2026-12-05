"""Packaging metadata matches the code, so a fresh install can run the app."""

from __future__ import annotations

import ast
import importlib
import sys
import tomllib
from pathlib import Path

import memorymesh

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "memorymesh"
# Import name -> distribution name, where they differ.
DIST = {"yaml": "pyyaml", "dateutil": "python-dateutil"}


def _declared() -> set[str]:
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = set()
    for spec in meta["project"]["dependencies"]:
        names.add(spec.split(">")[0].split("=")[0].split("<")[0].strip().lower())
    return names


def _third_party_imports() -> set[str]:
    found = set()
    for path in PKG.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    return {m for m in found if m not in sys.stdlib_module_names and m != "memorymesh"}


def test_every_third_party_import_is_declared():
    declared = _declared()
    missing = {m for m in _third_party_imports() if DIST.get(m, m).lower() not in declared}
    assert not missing, f"imported but not in pyproject dependencies: {sorted(missing)}"


def test_requirements_txt_covers_pyproject():
    req = {
        line.split(">")[0].split("=")[0].strip().lower()
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    assert _declared() <= req


def test_hosted_requirements_cover_every_import():
    hosted = {
        line.split(">")[0].split("=")[0].strip().lower()
        for line in (ROOT / "requirements-web.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    missing = {m for m in _third_party_imports() if DIST.get(m, m).lower() not in hosted}
    assert not missing, f"requirements-web.txt is missing: {sorted(missing)}"


def test_console_scripts_resolve_and_version_matches():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["version"] == memorymesh.__version__
    for target in meta["project"]["scripts"].values():
        module, attr = target.split(":")
        assert callable(getattr(importlib.import_module(module), attr))
