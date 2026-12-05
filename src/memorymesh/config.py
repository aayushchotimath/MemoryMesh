"""Configuration and project paths."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = PROJECT_ROOT / "src"
DATA_DIR = PROJECT_ROOT / "data"
DEMO_DIR = PROJECT_ROOT / "demo"
ASSETS_DIR = PROJECT_ROOT / "assets"

DEFAULT_DB = DATA_DIR / "memorymesh.db"
POLICIES_PATH = PROJECT_ROOT / "policies.yaml"
DEFAULT_PROJECT = "atlas"
DEFAULT_PROJECT_NAME = "Atlas Engineering"


def db_path(explicit: str | Path | None = None) -> Path:
    """Resolve the SQLite path, honouring MEMORYMESH_DB."""

    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("MEMORYMESH_DB")
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_DB


def project_id(explicit: str | None = None) -> str:
    return explicit or os.environ.get("MEMORYMESH_PROJECT") or DEFAULT_PROJECT
