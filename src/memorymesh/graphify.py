"""Adapter for Graphify's graph.json envelope.

Graphify relations are imported with conservative cardinality: calls/imports and
unknown relations default to many/multi, so a code graph cannot fabricate value
conflicts.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .clock import today_iso
from .config import DEFAULT_PROJECT
from .ids import norm_predicate, parse_scope
from .models import CandidateFact, EvidenceIn
from .store import record_fact

NODE_TYPE_MAP = {
    "code": "code",
    "document": "document",
    "paper": "paper",
    "rationale": "decision",
    "concept": "concept",
    "image": "concept",
}


def load_graphify(source: str | Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(source, dict):
        return source
    path = Path(source)
    return json.loads(path.read_text(encoding="utf-8"))


def _score(link: dict[str, Any]) -> float:
    value = link.get("confidence_score")
    if isinstance(value, (int, float)):
        return max(0.0, min(1.0, float(value)))
    label = str(link.get("confidence", "INFERRED")).upper()
    return {"EXTRACTED": 1.0, "INFERRED": 0.55, "AMBIGUOUS": 0.2}.get(label, 0.55)


def _scope(link: dict[str, Any]) -> dict[str, str]:
    context = link.get("context")
    if isinstance(context, dict):
        return {str(key): str(value) for key, value in context.items()}
    text = str(context or "").strip()
    if "=" in text:
        return parse_scope(text.replace(",", ";").replace(" ", ""))
    if text and text.lower() not in {"code", "graph", "none"}:
        return {"env": text}
    return {}


def graphify_candidates(
    data: dict[str, Any],
    default_date: str | None = None,
    source_name: str = "graph.json",
) -> list[CandidateFact]:
    default_date = default_date or today_iso()
    nodes = {str(node.get("id")): node for node in data.get("nodes", []) if node.get("id") is not None}
    links = data.get("links") or data.get("edges") or []
    candidates: list[CandidateFact] = []
    for link in links:
        source_id = str(link.get("source", link.get("_src", "")))
        target_id = str(link.get("target", link.get("_tgt", "")))
        source_node = nodes.get(source_id)
        target_node = nodes.get(target_id)
        if not source_node or not target_node:
            continue
        subject = str(source_node.get("label") or source_node.get("id") or source_id)
        obj = str(target_node.get("label") or target_node.get("id") or target_id)
        relation = norm_predicate(str(link.get("relation") or "relates_to"))
        source_type = NODE_TYPE_MAP.get(str(source_node.get("file_type", "concept")), "concept")
        object_type = NODE_TYPE_MAP.get(str(target_node.get("file_type", "concept")), "concept")
        confidence = _score(link)
        source_file = link.get("source_file") or source_node.get("source_file") or f"graphify://{source_name}"
        location = link.get("source_location") or source_node.get("source_location")
        evidence = EvidenceIn(
            source_kind="code" if source_type == "code" else "import",
            source_uri=str(source_file),
            source_location=str(location) if location else None,
            excerpt=f"Graphify: {subject} --{relation}--> {obj}",
            trust_level="reviewed" if confidence >= 0.9 else "untrusted",
            extractor="graphify-adapter/0.1",
        )
        candidates.append(
            CandidateFact(
                subject=subject,
                subject_type=source_type,
                predicate=relation,
                object=obj,
                object_type=object_type,
                object_kind="entity",
                scope=_scope(link),
                valid_from=link.get("valid_from") or default_date,
                valid_to=link.get("valid_to"),
                confidence=confidence,
                authority=0.5,
                change="assert",
                statement=f"Imported from Graphify: {subject} {relation.replace('_', ' ')} {obj}.",
                evidence=[evidence],
                actor="import:graphify",
            )
        )
    return candidates


def import_graphify(
    conn: sqlite3.Connection,
    source: str | Path | dict[str, Any],
    project_id: str = DEFAULT_PROJECT,
    default_date: str | None = None,
    actor: str = "import:graphify",
) -> dict[str, Any]:
    data = load_graphify(source)
    source_name = str(source) if not isinstance(source, dict) else "graph.json"
    candidates = graphify_candidates(data, default_date, source_name)
    results = []
    counts: dict[str, int] = {}
    duplicates = 0
    for candidate in candidates:
        result = record_fact(conn, project_id, candidate, actor=actor)
        counts[result.outcome] = counts.get(result.outcome, 0) + 1
        is_duplicate = bool(result.duplicate or result.outcome == "DUPLICATE")
        if is_duplicate:
            duplicates += 1
        results.append(
            {
                "outcome": result.outcome,
                "reason": result.reason,
                "fact_id": result.fact_id,
                "conflict_id": result.conflict_id,
                "statement": candidate.display_statement(),
                "duplicate": is_duplicate,
            }
        )
    return {
        "nodes": len(data.get("nodes", [])),
        "links": len(data.get("links") or data.get("edges") or []),
        "imported": len(candidates),
        "counts": counts,
        "duplicates": duplicates,
        "results": results,
    }
