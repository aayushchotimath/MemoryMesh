"""Export Graphify-compatible graph.json and fact JSONL.

The graph.json serialization invariants are adapted from graphify/export.py
(Apache-2.0); modified for MemoryMesh facts. See NOTICE for attribution.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import networkx as nx

from .config import DEFAULT_PROJECT
from .events import last_seq
from .graph import project
from .query import current_facts

GRAPHIFY_FILE_TYPES = {
    "service": "concept",
    "technology": "concept",
    "team": "concept",
    "concept": "concept",
    "code": "code",
    "repository": "code",
    "package": "code",
    "directory": "code",
    "file": "code",
    "module": "code",
    "class": "code",
    "function": "code",
    "method": "code",
    "symbol": "code",
    "api_endpoint": "code",
    "dependency": "concept",
    "configuration": "document",
    "doc": "document",
    "documentation": "document",
    "document": "document",
    "commit": "rationale",
    "paper": "paper",
    "decision": "rationale",
    "rationale": "rationale",
    "image": "image",
    "literal": "concept",
}


def _node_payload(node_id: str, attrs: dict[str, Any]) -> dict[str, Any]:
    entity_type = attrs.get("entity_type", "concept")
    sources = sorted(attrs.get("source_files") or [])
    evidence_locs = [
        ev.get("source_location")
        for ev in (attrs.get("evidence") or [])
        if ev.get("source_location")
    ]
    return {
        "id": node_id,
        "label": attrs.get("label", node_id),
        "file_type": GRAPHIFY_FILE_TYPES.get(entity_type, "concept"),
        "source_file": sources[0] if sources else None,
        "source_location": evidence_locs[0] if evidence_locs else None,
        "community": None,
        "community_name": None,
        "norm_label": attrs.get("label", node_id).lower().replace(" ", "_"),
        "memorymesh": {
            "entity_type": entity_type,
            "status": attrs.get("status", "active"),
            "contested": bool(attrs.get("contested")),
            "fact_count": int(attrs.get("fact_count", 0)),
        },
    }


def _link_payload(source: str, target: str, attrs: dict[str, Any]) -> dict[str, Any]:
    sources = list(attrs.get("sources") or [])
    evidence_locs = [
        ev.get("source_location")
        for ev in (attrs.get("evidence") or [])
        if ev.get("source_location")
    ]
    return {
        "source": source,
        "target": target,
        "relation": attrs.get("relation", ""),
        "confidence": attrs.get("confidence", "INFERRED"),
        "confidence_score": float(attrs.get("confidence_score", 0.55)),
        "source_file": sources[0] if sources else None,
        "source_location": evidence_locs[0] if evidence_locs else None,
        "weight": 1.0,
        "also_seen": sources[1:] if len(sources) > 1 else [],
        "context": attrs.get("scope") or "",
        "_src": source,
        "_tgt": target,
        "memorymesh": {
            "fact_id": attrs.get("fact_id"),
            "status": attrs.get("status"),
            "valid_from": attrs.get("valid_from"),
            "valid_to": attrs.get("valid_to"),
            "recorded_at": attrs.get("recorded_at"),
            "evidence_count": int(attrs.get("evidence_count", 0)),
            "contested": bool(attrs.get("contested")),
            "statement": attrs.get("statement"),
        },
    }


def graphify_payload(graph: nx.MultiDiGraph, meta: dict[str, Any]) -> dict[str, Any]:
    nodes = [_node_payload(node_id, attrs) for node_id, attrs in graph.nodes(data=True)]
    links = [
        _link_payload(source, target, attrs)
        for source, target, _key, attrs in graph.edges(keys=True, data=True)
    ]
    return {
        "directed": True,
        "multigraph": True,
        "graph": {
            "schema_version": 1,
            "generator": "memorymesh",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "memorymesh": meta,
        },
        "nodes": nodes,
        "links": links,
        "hyperedges": [],
    }


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=path.stem, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def export_graph_json(
    conn: sqlite3.Connection,
    path: str | Path,
    project_id: str = DEFAULT_PROJECT,
    as_of: str | None = None,
    as_known: str | None = None,
    include_contested: bool = True,
    env: str | None = None,
) -> dict[str, Any]:
    graph = project(
        conn,
        project_id,
        as_of=as_of,
        as_known=as_known,
        include_contested=include_contested,
        env=env,
    )
    meta = {
        "schema_version": 1,
        "project_id": project_id,
        "as_of": as_of,
        "as_known": as_known,
        "event_watermark": last_seq(conn),
        "node_count": graph.number_of_nodes(),
        "edge_count": graph.number_of_edges(),
    }
    payload = graphify_payload(graph, meta)
    _atomic_write(Path(path), json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    return payload


def export_facts_jsonl(
    conn: sqlite3.Connection,
    path: str | Path,
    project_id: str = DEFAULT_PROJECT,
) -> int:
    facts = current_facts(conn, project_id, include_contested=True, include_historical=True)
    lines = [json.dumps(fact, ensure_ascii=False, default=str) for fact in facts]
    _atomic_write(Path(path), "\n".join(lines) + ("\n" if lines else ""))
    return len(lines)
