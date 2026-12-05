"""NetworkX projection and Cytoscape-friendly serialization.

The projection is the read model behind the Knowledge Graph page. It supports
explicit temporal status filters (current, historical, superseded, contested and
all) while keeping the Graphify-compatible export unchanged by default.
"""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

import networkx as nx

from . import ACTIVE_STATUSES, HISTORICAL_STATUSES
from .config import DEFAULT_PROJECT
from .query import as_known_facts, as_of_facts, list_facts

NODE_COLORS = {
    "service": "#ff4da6",
    "technology": "#3dd68c",
    "team": "#f5a524",
    "concept": "#ff7ac3",
    "literal": "#94a3b8",
    "code": "#38bdf8",
    "repository": "#ff4da6",
    "package": "#ff85c0",
    "directory": "#60a5fa",
    "file": "#38bdf8",
    "module": "#2dd4bf",
    "class": "#fbbf24",
    "function": "#3dd68c",
    "method": "#34d399",
    "dependency": "#f97316",
    "configuration": "#a3e635",
    "api_endpoint": "#fb7185",
    "documentation": "#93c5fd",
    "document": "#a1a1aa",
    "commit": "#facc15",
    "decision": "#fb7185",
}
EDGE_COLORS = {
    "asserted": "#ff66b5",
    "confirmed": "#3dd68c",
    "contested": "#f85149",
    "superseded": "#64748b",
    "retracted": "#d29922",
    "expired": "#64748b",
}

# The graph page exposes these filters. "current" remains the default so the
# Graphify export and every existing caller keep their previous meaning.
GRAPH_STATUS_FILTERS: dict[str, tuple[str, ...]] = {
    "current": tuple(ACTIVE_STATUSES),
    "historical": tuple(HISTORICAL_STATUSES),
    "superseded": ("superseded",),
    "retracted": ("retracted",),
    "contested": ("contested",),
    "all": tuple(ACTIVE_STATUSES) + tuple(HISTORICAL_STATUSES),
}

GRAPH_FILTER_LABELS: dict[str, str] = {
    "current": "Current knowledge",
    "historical": "Historical knowledge",
    "superseded": "Superseded knowledge",
    "contested": "Contested knowledge",
    "retracted": "Retracted knowledge",
    "all": "All knowledge",
}


def _literal_node_id(project_id: str, label: str) -> str:
    digest = hashlib.sha256(f"{project_id}|{label}".encode("utf-8")).hexdigest()[:20]
    return f"lit_{digest}"


def _lineage_history(
    conn: sqlite3.Connection, project_id: str
) -> dict[str, list[dict[str, Any]]]:
    """Every fact version grouped by lineage, independent of the active filter."""

    history: dict[str, list[dict[str, Any]]] = {}
    for view in list_facts(conn, project_id):
        history.setdefault(view["lineage_id"], []).append(view)
    for items in history.values():
        items.sort(key=lambda item: (item["version"], item["valid_from"], item["recorded_at"] or ""))
    return history


def _history_payload(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "fact_id": view["fact_id"],
            "subject_label": view["subject_label"],
            "predicate": view["predicate"],
            "predicate_label": view["predicate_label"],
            "object_label": view["object_label"],
            "status": view["status"],
            "valid_from": view["valid_from"],
            "valid_to": view["valid_to"],
            "recorded_at": view["recorded_at"],
            "superseded_at": view["superseded_at"],
            "statement": view["statement"],
            "confidence": view["confidence"],
            "sources": list(view.get("sources") or []),
        }
        for view in views
    ]


def _evidence_payload(fact: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": item.get("evidence_id"),
            "source_uri": item.get("source_uri"),
            "source_kind": item.get("source_kind"),
            "source_location": item.get("source_location"),
            "source_date": item.get("source_date"),
            "content_hash": item.get("content_hash"),
            "excerpt": item.get("excerpt"),
            "captured_at": item.get("captured_at"),
            "actor": item.get("actor"),
            "extractor": item.get("extractor"),
            "trust_level": item.get("trust_level"),
            "role": item.get("role"),
        }
        for item in fact.get("evidence", [])
    ]


def _select_facts(
    conn: sqlite3.Connection,
    project_id: str,
    as_of: str | None,
    as_known: str | None,
    include_contested: bool,
    env: str | None,
    status_filter: str,
) -> list[dict[str, Any]]:
    status_filter = status_filter if status_filter in GRAPH_STATUS_FILTERS else "current"
    temporal = bool(as_known or as_of)

    if as_known:
        facts = as_known_facts(
            conn, project_id, as_known, as_of, env=env, include_contested=include_contested
        )
    elif as_of:
        facts = as_of_facts(
            conn, project_id, as_of, env=env, include_contested=include_contested
        )
    else:
        facts = list_facts(
            conn, project_id, statuses=GRAPH_STATUS_FILTERS[status_filter], env=env
        )
        if not include_contested:
            facts = [fact for fact in facts if fact["status"] != "contested"]
        return facts

    # Temporal queries describe the world at a point in time. Only narrow them
    # when a caller explicitly asks for a non-current status bucket.
    if status_filter not in ("current", "all"):
        allowed = set(GRAPH_STATUS_FILTERS[status_filter])
        facts = [fact for fact in facts if fact["status"] in allowed]
    if not include_contested:
        facts = [fact for fact in facts if fact["status"] != "contested"]
    return facts


def project(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    as_of: str | None = None,
    as_known: str | None = None,
    include_contested: bool = True,
    env: str | None = None,
    status_filter: str = "current",
) -> nx.MultiDiGraph:
    """Project facts into a directed multigraph.

    ``status_filter`` is one of :data:`GRAPH_STATUS_FILTERS`; the default
    ``current`` preserves the original 1.0 behaviour used by Graphify export.
    """

    facts = _select_facts(
        conn, project_id, as_of, as_known, include_contested, env, status_filter
    )
    all_views = list_facts(conn, project_id)
    history: dict[str, list[dict[str, Any]]] = {}
    entity_history: dict[str, list[dict[str, Any]]] = {}
    for view in all_views:
        history.setdefault(view["lineage_id"], []).append(view)
        entity_history.setdefault(view["subject_id"], []).append(view)
        if view["object_entity_id"]:
            entity_history.setdefault(view["object_entity_id"], []).append(view)
        else:
            lit_id = _literal_node_id(project_id, str(view["object_label"]))
            entity_history.setdefault(lit_id, []).append(view)
    for items in history.values():
        items.sort(key=lambda item: (item["version"], item["valid_from"], item["recorded_at"] or ""))
    for items in entity_history.values():
        items.sort(key=lambda item: (item["valid_from"], item["recorded_at"] or "", item["fact_id"]))

    graph = nx.MultiDiGraph()
    entity_types: dict[str, str] = {}
    for row in conn.execute(
        "SELECT entity_id, entity_type, status FROM entities WHERE project_id=?", (project_id,)
    ).fetchall():
        entity_types[row["entity_id"]] = row["entity_type"]

    def add_node(node_id: str, label: str, entity_type: str) -> None:
        existing = graph.nodes.get(node_id)
        if existing is None:
            graph.add_node(
                node_id,
                label=label,
                entity_type=entity_type,
                statuses=set(),
                contested=False,
                historical=False,
                fact_count=0,
                source_files=set(),
                sources=set(),
                facts=[],
                evidence_map={},
                valid_froms=[],
                valid_tos=[],
                has_open_valid_to=False,
                confidences=[],
                conflict_ids=[],
            )

    for fact in facts:
        subject = fact["subject_id"]
        add_node(subject, fact["subject_label"], fact["subject_type"])
        if fact["object_entity_id"]:
            target = fact["object_entity_id"]
            add_node(
                target,
                fact["object_label"],
                fact["object_type"] or entity_types.get(target, "concept"),
            )
        else:
            target = _literal_node_id(project_id, str(fact["object_label"]))
            add_node(target, str(fact["object_label"]), "literal")

        status = fact["status"]
        contested = status == "contested"
        historical = status in HISTORICAL_STATUSES
        evidence_items = _evidence_payload(fact)
        fact_summary = {
            "fact_id": fact["fact_id"],
            "statement": fact["statement"],
            "subject_label": fact["subject_label"],
            "relation": fact["predicate_label"],
            "object_label": fact["object_label"],
            "status": status,
            "confidence": float(fact["confidence"]),
            "authority": float(fact["authority"]),
            "valid_from": fact["valid_from"],
            "valid_to": fact["valid_to"],
            "recorded_at": fact["recorded_at"],
            "conflict_id": fact["conflict_id"],
            "sources": list(fact["sources"]),
        }
        for node_id in (subject, target):
            node = graph.nodes[node_id]
            node["fact_count"] += 1
            node["statuses"].add(status)
            node["contested"] = node["contested"] or contested
            node["facts"].append(fact_summary)
            node["valid_froms"].append(fact["valid_from"])
            if fact["valid_to"] is None:
                node["has_open_valid_to"] = True
            else:
                node["valid_tos"].append(fact["valid_to"])
            node["confidences"].append(float(fact["confidence"]))
            if fact["conflict_id"] and fact["conflict_id"] not in node["conflict_ids"]:
                node["conflict_ids"].append(fact["conflict_id"])
            for source in fact["sources"]:
                node["source_files"].add(source)
                node["sources"].add(source)
            for ev in evidence_items:
                ev_key = ev.get("evidence_id") or f"{ev.get('source_uri')}|{ev.get('source_location')}"
                if ev_key not in node["evidence_map"]:
                    node["evidence_map"][ev_key] = ev

        lineage_views = history.get(fact["lineage_id"], [fact])
        graph.add_edge(
            subject,
            target,
            key=fact["fact_id"],
            fact_id=fact["fact_id"],
            relation=fact["predicate"],
            relation_label=fact["predicate_label"],
            confidence="EXTRACTED" if fact["confidence"] >= 0.9 else (
                "INFERRED" if fact["confidence"] >= 0.5 else "AMBIGUOUS"
            ),
            confidence_score=fact["confidence"],
            authority=fact["authority"],
            status=status,
            contested=contested,
            historical=historical,
            valid_from=fact["valid_from"],
            valid_to=fact["valid_to"],
            recorded_at=fact["recorded_at"],
            superseded_at=fact["superseded_at"],
            evidence_count=fact["evidence_count"],
            sources=fact["sources"],
            source_kinds=fact["source_kinds"],
            scope=fact["scope_key"],
            scope_map=fact["scope"],
            statement=fact["statement"],
            conflict_id=fact["conflict_id"],
            evidence=evidence_items,
            history=_history_payload(lineage_views),
        )

    # Derive node-level presentation state after all edges are known.
    for node_id, node in graph.nodes(data=True):
        statuses = node.get("statuses") or set()
        node["historical"] = bool(statuses) and all(
            status in HISTORICAL_STATUSES for status in statuses
        )
        node["status"] = "historical" if node["historical"] else "active"
        node["sources"] = sorted(node.get("sources") or [])
        node["source_files"] = set(node.get("source_files") or [])
        valid_froms = [v for v in node.pop("valid_froms", []) if v]
        valid_tos = [v for v in node.pop("valid_tos", []) if v]
        has_open = node.pop("has_open_valid_to", False)
        confs = node.pop("confidences", [])
        ev_map = node.pop("evidence_map", {})
        node["valid_from"] = min(valid_froms) if valid_froms else None
        node["valid_to"] = None if has_open else (max(valid_tos) if valid_tos else None)
        node["confidence_avg"] = round(sum(confs) / len(confs), 2) if confs else None
        node["evidence"] = list(ev_map.values())
        node["history"] = _history_payload(entity_history.get(node_id, []))
    return graph


def to_cytoscape(graph: nx.MultiDiGraph) -> dict[str, Any]:
    nodes = []
    for node_id, attrs in graph.nodes(data=True):
        node_type = attrs.get("entity_type", "concept")
        nodes.append(
            {
                "data": {
                    "id": node_id,
                    "label": attrs.get("label", node_id),
                    "type": node_type,
                    "status": attrs.get("status", "active"),
                    "contested": bool(attrs.get("contested")),
                    "historical": bool(attrs.get("historical")),
                    "fact_count": int(attrs.get("fact_count", 0)),
                    "valid_from": attrs.get("valid_from"),
                    "valid_to": attrs.get("valid_to"),
                    "confidence_avg": attrs.get("confidence_avg"),
                    "conflict_ids": list(attrs.get("conflict_ids") or []),
                    "sources": list(attrs.get("sources") or []),
                    "facts": list(attrs.get("facts") or []),
                    "evidence": list(attrs.get("evidence") or []),
                    "history": list(attrs.get("history") or []),
                    "color": NODE_COLORS.get(node_type, "#8b949e"),
                }
            }
        )
    edges = []
    for source, target, key, attrs in graph.edges(keys=True, data=True):
        status = attrs.get("status", "asserted")
        contested = bool(attrs.get("contested"))
        historical = bool(attrs.get("historical"))
        rel_label = attrs.get("relation_label", attrs.get("relation", ""))
        display_label = (
            f"{rel_label} · {status}"
            if status in {"contested", "superseded", "retracted", "expired"}
            else rel_label
        )
        line_style = "dashed" if contested else ("dotted" if historical else "solid")
        edges.append(
            {
                "data": {
                    "id": attrs.get("fact_id", str(key)),
                    "source": source,
                    "target": target,
                    "label": rel_label,
                    "display_label": display_label,
                    "relation": attrs.get("relation", ""),
                    "status": status,
                    "contested": contested,
                    "historical": historical,
                    "line_style": line_style,
                    "confidence": float(attrs.get("confidence_score", 0.0)),
                    "authority": float(attrs.get("authority") or 0.0),
                    "valid_from": attrs.get("valid_from"),
                    "valid_to": attrs.get("valid_to"),
                    "recorded_at": attrs.get("recorded_at"),
                    "superseded_at": attrs.get("superseded_at"),
                    "evidence_count": int(attrs.get("evidence_count", 0)),
                    "sources": list(attrs.get("sources") or []),
                    "scope": attrs.get("scope") or "",
                    "statement": attrs.get("statement") or "",
                    "conflict_id": attrs.get("conflict_id"),
                    "evidence": list(attrs.get("evidence") or []),
                    "history": list(attrs.get("history") or []),
                    "color": EDGE_COLORS.get(status, "#58a6ff"),
                    "dashed": bool(contested or historical),
                }
            }
        )
    return {
        "nodes": nodes,
        "edges": edges,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "contested_edges": sum(1 for edge in edges if edge["data"]["contested"]),
        "historical_edges": sum(1 for edge in edges if edge["data"]["historical"]),
    }


def project_subgraph(
    conn: sqlite3.Connection,
    project_id: str = DEFAULT_PROJECT,
    *,
    max_nodes: int = 200,
    max_edges: int = 400,
    focus_entity_id: str | None = None,
    hops: int = 2,
    entity_types: Iterable[str] | None = None,
    predicates: Iterable[str] | None = None,
    path_prefix: str | None = None,
    status_filter: str = "current",
    as_of: str | None = None,
    as_known: str | None = None,
    include_contested: bool = True,
    env: str | None = None,
) -> dict[str, Any]:
    """Bounded, lazy graph projection for large repositories.

    Filters and ranks nodes/edges in SQL before hydrating :func:`row_to_view`
    records so multi-thousand-file repositories never load all facts into RAM
    or Cytoscape at once.
    """

    from .query import FACT_SQL, row_to_view

    status_filter = status_filter if status_filter in GRAPH_STATUS_FILTERS else "current"
    allowed_statuses = list(GRAPH_STATUS_FILTERS[status_filter])
    if not include_contested:
        allowed_statuses = [s for s in allowed_statuses if s != "contested"]

    if as_of or as_known or not allowed_statuses:
        full_graph = project(
            conn,
            project_id,
            as_of=as_of,
            as_known=as_known,
            include_contested=include_contested,
            env=env,
            status_filter=status_filter,
        )
        total_n = full_graph.number_of_nodes()
        total_e = full_graph.number_of_edges()
        if focus_entity_id and focus_entity_id in full_graph:
            undirected = full_graph.to_undirected()
            keep = set(nx.single_source_shortest_path_length(undirected, focus_entity_id, cutoff=max(1, hops)).keys())
        else:
            keep = {
                n
                for n, _ in sorted(
                    full_graph.nodes(data=True),
                    key=lambda item: full_graph.degree(item[0]),
                    reverse=True,
                )[:max_nodes]
            }
        sub = full_graph.subgraph(list(keep)[:max_nodes]).copy()
        if sub.number_of_edges() > max_edges:
            keep_edges = list(sub.edges(keys=True))[:max_edges]
            trimmed = nx.MultiDiGraph()
            trimmed.add_nodes_from(sub.nodes(data=True))
            for u, v, k in keep_edges:
                trimmed.add_edge(u, v, key=k, **sub.edges[u, v, k])
            sub = trimmed
        return {
            "graph": sub,
            "total_nodes": total_n,
            "total_edges": total_e,
            "truncated": sub.number_of_nodes() < total_n or sub.number_of_edges() < total_e,
        }

    placeholders = ",".join("?" for _ in allowed_statuses)
    base_where = [f"f.project_id=? AND f.status IN ({placeholders})"]
    base_params: list[Any] = [project_id, *allowed_statuses]
    if env:
        base_where.append("lower(f.scope_key) LIKE ?")
        base_params.append(f"%env={env.lower()}%")

    total_edges_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM facts f WHERE {' AND '.join(base_where)}", base_params
    ).fetchone()
    total_nodes_row = conn.execute(
        "SELECT COUNT(*) AS n FROM entities WHERE project_id=?", (project_id,)
    ).fetchone()
    total_edges = int(total_edges_row["n"])
    total_nodes = int(total_nodes_row["n"])

    if total_edges <= max_edges and total_nodes <= max_nodes and not (
        focus_entity_id or entity_types or predicates or path_prefix
    ):
        g = project(
            conn,
            project_id,
            include_contested=include_contested,
            env=env,
            status_filter=status_filter,
        )
        return {"graph": g, "total_nodes": total_nodes, "total_edges": total_edges, "truncated": False}

    # Candidate edge filtering in SQL
    edge_clauses = list(base_where)
    edge_params = list(base_params)
    if predicates:
        plist = list(predicates)
        edge_clauses.append(f"f.predicate IN ({','.join('?' for _ in plist)})")
        edge_params.extend(plist)
    if entity_types:
        tlist = list(entity_types)
        edge_clauses.append(
            f"(se.entity_type IN ({','.join('?' for _ in tlist)}) OR "
            f"(oe.entity_type IS NOT NULL AND oe.entity_type IN ({','.join('?' for _ in tlist)})))"
        )
        edge_params.extend(tlist)
        edge_params.extend(tlist)
    if path_prefix:
        like_pat = f"%{path_prefix}%"
        edge_clauses.append("(se.label LIKE ? OR COALESCE(oe.label, f.object_literal, '') LIKE ?)")
        edge_params.extend([like_pat, like_pat])

    selected_nodes: set[str] | None = None
    if focus_entity_id:
        selected_nodes = {focus_entity_id}
        frontier = {focus_entity_id}
        for _ in range(max(1, hops)):
            if not frontier or len(selected_nodes) >= max_nodes:
                break
            f_list = list(frontier)
            f_ph = ",".join("?" for _ in f_list)
            nbr_rows = conn.execute(
                f"SELECT f.subject_id, f.object_entity_id FROM facts f "
                f"WHERE f.project_id=? AND f.status IN ({placeholders}) "
                f"AND f.object_entity_id IS NOT NULL "
                f"AND (f.subject_id IN ({f_ph}) OR f.object_entity_id IN ({f_ph})) "
                f"LIMIT ?",
                [project_id, *allowed_statuses, *f_list, *f_list, max_edges * 2],
            ).fetchall()
            nxt: set[str] = set()
            for r in nbr_rows:
                for nid in (r["subject_id"], r["object_entity_id"]):
                    if nid and nid not in selected_nodes:
                        selected_nodes.add(nid)
                        nxt.add(nid)
                        if len(selected_nodes) >= max_nodes:
                            break
                if len(selected_nodes) >= max_nodes:
                    break
            frontier = nxt

    if selected_nodes:
        nlist = list(selected_nodes)
        nph = ",".join("?" for _ in nlist)
        edge_clauses.append(f"(f.subject_id IN ({nph}) AND (f.object_entity_id IN ({nph}) OR f.object_entity_id IS NULL))")
        edge_params.extend(nlist)
        edge_params.extend(nlist)
    else:
        hub_rows = conn.execute(
            f"SELECT se.entity_id, COUNT(*) AS deg FROM facts f "
            f"JOIN entities se ON se.entity_id=f.subject_id "
            f"LEFT JOIN entities oe ON oe.entity_id=f.object_entity_id "
            f"WHERE {' AND '.join(edge_clauses)} "
            f"GROUP BY se.entity_id ORDER BY deg DESC LIMIT ?",
            [*edge_params, max_nodes],
        ).fetchall()
        hubs = [r["entity_id"] for r in hub_rows]
        if hubs:
            hph = ",".join("?" for _ in hubs)
            edge_clauses.append(f"(f.subject_id IN ({hph}) OR f.object_entity_id IN ({hph}))")
            edge_params.extend(hubs)
            edge_params.extend(hubs)

    sql = (
        FACT_SQL
        + " WHERE "
        + " AND ".join(edge_clauses)
        + " ORDER BY f.confidence DESC, f.valid_from DESC, f.recorded_at DESC LIMIT ?"
    )
    rows = conn.execute(sql, [*edge_params, max_edges]).fetchall()
    facts = [row_to_view(conn, row) for row in rows]

    g = nx.MultiDiGraph()
    node_seen_count: dict[str, int] = {}

    def _ensure_node(nid: str, label: str, ntype: str) -> None:
        if nid not in g:
            if g.number_of_nodes() >= max_nodes and (not focus_entity_id or nid != focus_entity_id):
                return
            g.add_node(
                nid,
                label=label,
                entity_type=ntype,
                statuses=set(),
                contested=False,
                historical=False,
                fact_count=0,
                source_files=set(),
                sources=set(),
                facts=[],
                evidence=[],
                valid_from=None,
                valid_to=None,
                confidence_avg=None,
                conflict_ids=[],
                history=[],
            )
            node_seen_count[nid] = 0

    for fact in facts:
        sid = fact["subject_id"]
        _ensure_node(sid, fact["subject_label"], fact["subject_type"])
        if fact["object_entity_id"]:
            tid = fact["object_entity_id"]
            _ensure_node(tid, fact["object_label"], fact["object_type"] or "concept")
        else:
            tid = _literal_node_id(project_id, str(fact["object_label"]))
            _ensure_node(tid, str(fact["object_label"]), "literal")
        if sid not in g or tid not in g:
            continue
        status = fact["status"]
        contested = status == "contested"
        historical = status in HISTORICAL_STATUSES
        ev_items = _evidence_payload(fact)
        for nid in (sid, tid):
            node = g.nodes[nid]
            node["fact_count"] += 1
            node["statuses"].add(status)
            node["contested"] = node["contested"] or contested
            for src in fact["sources"]:
                node["source_files"].add(src)
                node["sources"].add(src)
            node["facts"].append(
                {
                    "fact_id": fact["fact_id"],
                    "statement": fact["statement"],
                    "subject_label": fact["subject_label"],
                    "relation": fact["predicate_label"],
                    "object_label": fact["object_label"],
                    "status": status,
                    "confidence": float(fact["confidence"]),
                    "authority": float(fact["authority"]),
                    "valid_from": fact["valid_from"],
                    "valid_to": fact["valid_to"],
                    "recorded_at": fact["recorded_at"],
                    "conflict_id": fact["conflict_id"],
                    "sources": list(fact["sources"]),
                }
            )
            if len(node["evidence"]) < 8:
                node["evidence"].extend(ev_items[:2])
        g.add_edge(
            sid,
            tid,
            key=fact["fact_id"],
            fact_id=fact["fact_id"],
            relation=fact["predicate"],
            relation_label=fact["predicate_label"],
            confidence="EXTRACTED" if fact["confidence"] >= 0.9 else ("INFERRED" if fact["confidence"] >= 0.5 else "AMBIGUOUS"),
            confidence_score=fact["confidence"],
            authority=fact["authority"],
            status=status,
            contested=contested,
            historical=historical,
            valid_from=fact["valid_from"],
            valid_to=fact["valid_to"],
            recorded_at=fact["recorded_at"],
            superseded_at=fact["superseded_at"],
            evidence_count=fact["evidence_count"],
            sources=fact["sources"],
            source_kinds=fact["source_kinds"],
            scope=fact["scope_key"],
            scope_map=fact["scope"],
            statement=fact["statement"],
            conflict_id=fact["conflict_id"],
            evidence=ev_items,
            history=[{"fact_id": fact["fact_id"], "subject_label": fact["subject_label"],
                      "predicate_label": fact["predicate_label"], "object_label": fact["object_label"],
                      "status": status, "valid_from": fact["valid_from"], "valid_to": fact["valid_to"],
                      "recorded_at": fact["recorded_at"], "statement": fact["statement"],
                      "confidence": fact["confidence"], "sources": list(fact["sources"])}],
        )

    for _nid, node in g.nodes(data=True):
        statuses = node.get("statuses") or set()
        node["historical"] = bool(statuses) and all(s in HISTORICAL_STATUSES for s in statuses)
        node["status"] = "historical" if node["historical"] else "active"
        node["sources"] = sorted(node.get("sources") or [])
        node["source_files"] = set(node.get("source_files") or [])

    return {
        "graph": g,
        "total_nodes": total_nodes,
        "total_edges": total_edges,
        "truncated": g.number_of_nodes() < total_nodes or g.number_of_edges() < total_edges,
    }


def graph_stats(graph: nx.MultiDiGraph) -> dict[str, int]:
    return {
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "components": nx.number_weakly_connected_components(graph) if graph.number_of_nodes() else 0,
        "contested": sum(1 for _, _, _, attrs in graph.edges(keys=True, data=True) if attrs.get("contested")),
        "historical": sum(
            1 for _, _, _, attrs in graph.edges(keys=True, data=True) if attrs.get("historical")
        ),
    }
