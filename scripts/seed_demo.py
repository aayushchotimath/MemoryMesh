#!/usr/bin/env python
"""Seed the Atlas demo dataset into a SQLite database.

Examples:
    py scripts/seed_demo.py --reset
    py scripts/seed_demo.py --db data/demo_atlas.db --reset
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from memorymesh.config import DEFAULT_PROJECT  # noqa: E402
from memorymesh.demo_data import seed_atlas  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the Atlas demo into MemoryMesh.")
    parser.add_argument("--db", default=None, help="SQLite path (default: data/memorymesh.db)")
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="Project id (default: atlas)")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete the target database first, then seed from scratch.",
    )
    args = parser.parse_args()

    summary = seed_atlas(args.db, project_id=args.project, reset=args.reset)
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
