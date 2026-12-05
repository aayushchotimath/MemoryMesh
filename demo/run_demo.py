#!/usr/bin/env python
"""Repeatable, terminal-only MemoryMesh demonstration.

Run from the project root:

    py demo/run_demo.py
    py demo/run_demo.py --no-reset
    py demo/run_demo.py --resolve

The script resets a dedicated demo database by default, seeds the fictional Atlas
project, and prints the ingestion outcomes (including explicit DUPLICATE on
--no-reset), valid-time vs. transaction-time queries, source provenance,
deterministic conflict intelligence + human resolution, and a ledger check.
It never calls a paid API.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from memorymesh.config import DEFAULT_PROJECT  # noqa: E402
from memorymesh.db import connect  # noqa: E402
from memorymesh.demo_data import seed_atlas  # noqa: E402
from memorymesh.events import verify_chain  # noqa: E402
from memorymesh.export import export_graph_json  # noqa: E402
from memorymesh.query import (  # noqa: E402
    as_known_facts,
    as_of_facts,
    current_facts,
    fact_events,
    list_conflicts,
    search,
    stats,
)
from memorymesh.store import resolve_conflict  # noqa: E402

BAR = "=" * 78


def title(text: str) -> None:
    print(f"\n{BAR}\n{text}\n{BAR}")


def fact_line(fact: dict[str, Any]) -> str:
    scope = fact.get("scope") or {}
    scope_text = ",".join(f"{key}={value}" for key, value in scope.items()) or "global"
    sources = ", ".join(fact.get("sources") or []) or "no source"
    recorded = (fact.get("recorded_at") or "")[:19].replace("T", " ")
    return (
        f"  [{fact['status']:<10}] {fact['subject_label']} {fact['predicate']} "
        f"{fact['object_label']} | {scope_text} | valid {fact['valid_from']} -> "
        f"{fact['valid_to'] or 'open'} | learned {recorded or 'n/a'} | "
        f"conf {fact['confidence']:.2f} | {sources}"
    )


def print_facts(facts: list[dict[str, Any]], with_provenance: bool = False) -> None:
    if not facts:
        print("  (none)")
        return
    for fact in facts:
        print(fact_line(fact))
        print(f"     fact_id={fact['fact_id']} evidence={fact['evidence_count']}")
        if with_provenance:
            for ev in fact.get("evidence") or []:
                sdate = ev.get("source_date") or "unrecorded"
                print(
                    f"     source: {ev.get('source_uri')} ({ev.get('source_kind')}, "
                    f"trust={ev.get('trust_level')}, source_date={sdate}, "
                    f"loc={ev.get('source_location') or 'n/a'})"
                )
                if ev.get("excerpt"):
                    print(f"     excerpt: \"{ev['excerpt']}\"")


def _print_resolution_walkthrough(
    conn: sqlite3.Connection, project_id: str, persist: bool
) -> None:
    if persist:
        target_conn = conn
    else:
        target_conn = sqlite3.connect(":memory:")
        target_conn.row_factory = sqlite3.Row
        conn.backup(target_conn)

    try:
        conflicts = list_conflicts(target_conn, project_id, status="open")
        if not conflicts:
            print("No open conflicts available to resolve.")
            return
        conflict = conflicts[0]
        suggestion = conflict.get("suggestion") or {}
        winner_id = suggestion.get("winner_fact_id") or conflict["members"][0]["fact_id"]
        winner_member = next(
            (m for m in conflict["members"] if m["fact_id"] == winner_id),
            conflict["members"][0],
        )
        rationale = (
            "ADR-012 is the reviewed migration record confirming Python 3.12; "
            "the Slack thread is retained as retracted history."
        )
        res = resolve_conflict(
            target_conn,
            conflict["conflict_id"],
            winner_id,
            method="human",
            rationale=rationale,
            actor="human:demo-reviewer",
        )
        mode_note = (
            "Persisted to demo database."
            if persist
            else "Simulated in an isolated copy (on-disk DB keeps the conflict open for UI demo)."
        )
        print(f"Resolution mode: {mode_note}")
        print(
            f"Resolved {res.conflict_id}: winner={winner_member['object_label']} ({res.winner_fact_id}), "
            f"retracted_losers={res.loser_fact_ids}"
        )
        print("Post-resolution active facts:")
        print_facts(current_facts(target_conn, project_id))

        retracted = [
            f
            for f in current_facts(target_conn, project_id, include_historical=True)
            if f["fact_id"] in res.loser_fact_ids
        ]
        print("\nRetained losing claim (never deleted):")
        print_facts(retracted, with_provenance=True)
        for loser in retracted:
            ev_types = [e["event_type"] for e in fact_events(target_conn, loser["fact_id"])]
            print(f"     audit trail: {' -> '.join(ev_types)}")

        print("\nHistorical query integrity after resolution:")
        print("  As of 2026-10-05 (valid time):")
        print_facts(as_of_facts(target_conn, project_id, as_of="2026-10-05"))
        print("  As known on 2026-10-19 (before resolution, contested state preserved):")
        print_facts(as_known_facts(target_conn, project_id, as_known="2026-10-19"))

        ok, bad_seq = verify_chain(target_conn)
        print(
            f"\nPost-resolution hash chain verified: {ok}"
            + ("" if ok else f" (first bad seq: {bad_seq})")
        )
    finally:
        if not persist:
            target_conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed and demonstrate MemoryMesh with Atlas.")
    parser.add_argument(
        "--db",
        default=str(ROOT / "data" / "demo_atlas.db"),
        help="Demo SQLite path (default: data/demo_atlas.db)",
    )
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="Project id (default: atlas)")
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Keep an existing demo database instead of rebuilding it.",
    )
    parser.add_argument(
        "--resolve",
        action="store_true",
        help="Persist the human conflict resolution step into the target database.",
    )
    args = parser.parse_args()

    target = Path(args.db).expanduser().resolve()
    title("1. Seeding the fictional Atlas engineering project")
    summary = seed_atlas(target, project_id=args.project, reset=not args.no_reset)
    print(f"Database: {target}")
    print(f"Seed file: {summary['seed_file']}")
    print(f"Outcomes: {summary['counts']}")
    print(
        f"Persisted writes: {summary.get('written_counts', {})} | "
        f"Duplicates skipped: {summary.get('duplicates', 0)}"
    )
    for result in summary["results"]:
        print(f"  {result['outcome']:<9} {result['statement']}")
        print(f"      reason: {result['reason']}")
        if result.get("fact_id"):
            print(f"      fact: {result['fact_id']}")
        if result.get("conflict_id"):
            print(f"      conflict: {result['conflict_id']}")

    conn = connect(target)
    try:
        title("2. Current belief & source provenance")
        print_facts(current_facts(conn, args.project), with_provenance=True)
        historical = [
            fact
            for fact in current_facts(conn, args.project, include_historical=True)
            if fact["status"] in {"superseded", "retracted", "expired"}
        ]
        print("\nHistorical facts preserved (never deleted):")
        print_facts(historical, with_provenance=True)

        title("3. Valid-time queries (what was true in the real world)")
        for checkpoint in ("2026-10-05", "2026-10-12", "2026-10-16", "2026-10-22", "2026-10-25"):
            print(f"\nAs of {checkpoint}:")
            print_facts(as_of_facts(conn, args.project, as_of=checkpoint))

        title("4. Transaction-time queries (what MemoryMesh believed when)")
        print("As known on 2026-10-12 (migration happened 2026-10-12, recorded 2026-10-13):")
        print_facts(as_known_facts(conn, args.project, as_known="2026-10-12"))
        print("\nAs known on 2026-10-20 (after Redis note, before Valkey):")
        print_facts(as_known_facts(conn, args.project, as_known="2026-10-20"))
        print("\nAs known on 2026-10-22 (Valkey cutover happened 2026-10-22, recorded 2026-10-23):")
        print_facts(as_known_facts(conn, args.project, as_known="2026-10-22"))

        title("5. Open conflict and deterministic arbitration intelligence")
        conflicts = list_conflicts(conn, args.project)
        if not conflicts:
            print("No open conflicts.")
        for conflict in conflicts:
            print(
                f"Conflict {conflict['conflict_id']}: {conflict['subject_label']} "
                f"{conflict['predicate']} scope={conflict['scope']} severity={conflict['severity']}"
            )
            for member in conflict["members"]:
                print(
                    f"  candidate {member['object_label']:<12} status={member['status']:<9} "
                    f"score={member['arbitration_score']} conf={member['confidence']:.2f} "
                    f"auth={member['authority']:.2f} sources={member['sources']}"
                )
            suggestion = conflict.get("suggestion") or {}
            winner = next(
                (
                    member["object_label"]
                    for member in conflict["members"]
                    if member["fact_id"] == suggestion.get("winner_fact_id")
                ),
                None,
            )
            print(f"  recommendation: {winner}")
            print(f"  explanation: {suggestion.get('reason')}")
            print(f"  decision events recorded: {len(conflict.get('decision_history') or [])}")

        title("6. Conflict detection and human resolution")
        _print_resolution_walkthrough(conn, args.project, persist=args.resolve)

        title("7. Context-aware retrieval with provenance")
        questions = [
            "What runtime does the production backend use?",
            "What does the legacy worker use?",
            "What cache does production use?",
        ]
        for question in questions:
            result = search(conn, args.project, question=question)
            print(f"\nQ: {question}")
            print(f"Mode: {result['mode']}")
            for fact in result["facts"][:4]:
                print(
                    f"  - {fact['subject_label']} {fact['predicate']} {fact['object_label']} "
                    f"[{fact['status']}] score={fact['score']} source={fact['sources']}"
                )

        title("8. Ledger and projection health")
        ok, bad_seq = verify_chain(conn)
        print(f"Hash chain verified: {ok}" + ("" if ok else f" (first bad seq: {bad_seq})"))
        print(f"Stats: {stats(conn, args.project)}")

        export_path = ROOT / "data" / "demo_graph.json"
        payload = export_graph_json(conn, export_path, args.project)
        print(
            f"Graphify-compatible export: {export_path} "
            f"({len(payload['nodes'])} nodes, {len(payload['links'])} links)"
        )
    finally:
        conn.close()

    title("9. Launch the interactive demo")
    print("The terminal walkthrough above is complete. To open the UI with this database:")
    print(f'  $env:MEMORYMESH_DB = "{target}"')
    print("  py -m streamlit run app.py")
    print("\nTo verify idempotent duplicate handling without resetting:")
    print("  py demo/run_demo.py --no-reset")
    print("Automated checks: py -m pytest -q")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
