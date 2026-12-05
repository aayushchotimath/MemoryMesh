import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import type { CyEdge, CyNode } from "./api";
import { shortLabel } from "./lib";

export interface GraphHandle {
  zoomIn: () => void;
  zoomOut: () => void;
  fit: () => void;
  focus: (id: string) => void;
}

interface Props {
  nodes: CyNode[];
  edges: CyEdge[];
  selected?: string | null;
  onSelect?: (sel: { kind: "node" | "edge"; id: string } | null) => void;
  onExpand?: (nodeId: string) => void;
  ariaLabel: string;
}

const TYPE_STYLE: Record<string, { bg: string; border: string; shape: cytoscape.Css.NodeShape }> = {
  repository: { bg: "#0A0A0A", border: "#0A0A0A", shape: "round-rectangle" },
  package: { bg: "#0A0A0A", border: "#0A0A0A", shape: "round-rectangle" },
  module: { bg: "#0A0A0A", border: "#0A0A0A", shape: "ellipse" },
  file: { bg: "#3D3D3D", border: "#3D3D3D", shape: "round-rectangle" },
  class: { bg: "#1364E2", border: "#1364E2", shape: "ellipse" },
  interface: { bg: "#1364E2", border: "#1364E2", shape: "diamond" },
  function: { bg: "#FFFFFF", border: "#1364E2", shape: "ellipse" },
  method: { bg: "#FFFFFF", border: "#7FA6EE", shape: "ellipse" },
  api_endpoint: { bg: "#067647", border: "#067647", shape: "round-rectangle" },
  documentation: { bg: "#F6F6F4", border: "#8A8A8A", shape: "round-rectangle" },
  config: { bg: "#F6F6F4", border: "#8A8A8A", shape: "round-rectangle" },
  service: { bg: "#0A0A0A", border: "#0A0A0A", shape: "ellipse" },
  technology: { bg: "#1364E2", border: "#1364E2", shape: "ellipse" },
};

export function typeStyle(t: string) {
  return TYPE_STYLE[t] || { bg: "#FFFFFF", border: "#6B6B6B", shape: "ellipse" as const };
}

function toElements(nodes: CyNode[], edges: CyEdge[]): ElementDefinition[] {
  const degree = new Map<string, number>();
  for (const e of edges) {
    degree.set(e.data.source, (degree.get(e.data.source) || 0) + 1);
    degree.set(e.data.target, (degree.get(e.data.target) || 0) + 1);
  }
  const els: ElementDefinition[] = nodes.map((n) => {
    const st = typeStyle(n.data.type);
    const d = degree.get(n.data.id) || 0;
    return {
      group: "nodes",
      data: {
        id: n.data.id,
        label: shortLabel(n.data.label, 28),
        size: Math.round(14 + Math.min(26, Math.sqrt(d) * 5)),
        bg: st.bg,
        border: n.data.contested ? "#B54708" : st.border,
        shape: st.shape,
        state: n.data.contested ? "contested" : n.data.historical ? "history" : "current",
      },
    };
  });
  const ids = new Set(nodes.map((n) => n.data.id));
  for (const e of edges) {
    if (!ids.has(e.data.source) || !ids.has(e.data.target)) continue;
    const state = e.data.contested ? "contested" : e.data.historical || e.data.line_style === "dotted" ? "history" : "current";
    els.push({
      group: "edges",
      data: { id: e.data.id, source: e.data.source, target: e.data.target, label: e.data.relation || e.data.label, state },
    });
  }
  return els;
}

const STYLE: cytoscape.StylesheetJson = [
  {
    selector: "node",
    style: {
      width: "data(size)",
      height: "data(size)",
      shape: "data(shape)" as any,
      "background-color": "data(bg)",
      "border-width": 2,
      "border-color": "data(border)",
      label: "data(label)",
      "font-family": "MM Helvetica, Helvetica, Arial, sans-serif",
      "font-size": 10,
      color: "#3D3D3D",
      "text-valign": "bottom",
      "text-margin-y": 5,
      "text-wrap": "ellipsis",
      "text-max-width": "120px",
      "min-zoomed-font-size": 7,
      "transition-property": "opacity, border-width",
      "transition-duration": 180,
    } as any,
  },
  { selector: 'node[state = "contested"]', style: { "border-width": 3, "border-style": "solid" } },
  { selector: 'node[state = "history"]', style: { opacity: 0.55, "border-style": "dashed" } },
  {
    selector: "edge",
    style: {
      width: 1.4,
      "line-color": "#9DB6E6",
      "target-arrow-color": "#9DB6E6",
      "target-arrow-shape": "triangle",
      "arrow-scale": 0.7,
      "curve-style": "bezier",
      label: "",
      "font-size": 9,
      "font-family": "MM Helvetica, Helvetica, Arial, sans-serif",
      color: "#6B6B6B",
      "text-background-color": "#FFFFFF",
      "text-background-opacity": 1,
      "text-background-padding": "2px",
      "text-rotation": "autorotate",
      "transition-property": "opacity, line-color, width",
      "transition-duration": 180,
    } as any,
  },
  { selector: 'edge[state = "contested"]', style: { "line-color": "#B54708", "target-arrow-color": "#B54708", "line-style": "dashed", width: 2 } },
  { selector: 'edge[state = "history"]', style: { "line-color": "#B5B5B5", "target-arrow-color": "#B5B5B5", "line-style": "dotted" } },
  { selector: ".faded", style: { opacity: 0.12 } },
  { selector: "edge.hl", style: { "line-color": "#1364E2", "target-arrow-color": "#1364E2", width: 2.4, label: "data(label)", opacity: 1, "z-index": 9 } },
  { selector: 'edge.hl[state = "contested"]', style: { "line-color": "#B54708", "target-arrow-color": "#B54708" } },
  { selector: "node.hl", style: { opacity: 1, "font-weight": "bold", color: "#0A0A0A", "z-index": 9 } },
  { selector: "node:selected, node.sel", style: { "border-width": 4, "border-color": "#1364E2", "overlay-opacity": 0 } },
  { selector: "edge:selected, edge.sel", style: { "line-color": "#1364E2", "target-arrow-color": "#1364E2", width: 3, label: "data(label)" } },
];

export const GraphCanvas = forwardRef<GraphHandle, Props>(function GraphCanvas({ nodes, edges, selected, onSelect, onExpand, ariaLabel }, ref) {
  const host = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const cb = useRef({ onSelect, onExpand });
  cb.current = { onSelect, onExpand };

  useEffect(() => {
    if (!host.current) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const cy = cytoscape({
      container: host.current,
      elements: toElements(nodes, edges),
      style: STYLE,
      minZoom: 0.15,
      maxZoom: 3,
      wheelSensitivity: 0.25,
      boxSelectionEnabled: false,
      layout: { name: "preset" },
    });
    cyRef.current = cy;
    const big = nodes.length > 140;
    cy.layout({
      name: "cose",
      animate: !reduce && !big,
      animationDuration: 600,
      animationEasing: "ease-out-cubic" as any,
      randomize: true,
      nodeRepulsion: () => (big ? 9000 : 14000),
      idealEdgeLength: () => (big ? 60 : 90),
      gravity: 0.35,
      numIter: big ? 600 : 1200,
      padding: 40,
      fit: true,
    } as any).run();

    const clearHl = () => cy.elements().removeClass("faded hl");
    const highlight = (id: string) => {
      const el = cy.getElementById(id);
      if (!el.length) return;
      const hood = el.isNode() ? el.closedNeighborhood() : (el as unknown as cytoscape.EdgeCollection).union((el as unknown as cytoscape.EdgeCollection).connectedNodes());
      cy.elements().addClass("faded");
      hood.removeClass("faded").addClass("hl");
    };
    cy.on("tap", "node", (e) => cb.current.onSelect?.({ kind: "node", id: e.target.id() }));
    cy.on("tap", "edge", (e) => cb.current.onSelect?.({ kind: "edge", id: e.target.id() }));
    cy.on("dbltap", "node", (e) => cb.current.onExpand?.(e.target.id()));
    cy.on("tap", (e) => {
      if (e.target === cy) cb.current.onSelect?.(null);
    });
    cy.on("mouseover", "node", (e) => {
      if (!cy.$(".sel").length) highlight(e.target.id());
      host.current && (host.current.style.cursor = "pointer");
    });
    cy.on("mouseout", "node", () => {
      if (!cy.$(".sel").length) clearHl();
      host.current && (host.current.style.cursor = "");
    });
    cy.on("mouseover", "edge", () => host.current && (host.current.style.cursor = "pointer"));
    cy.on("mouseout", "edge", () => host.current && (host.current.style.cursor = ""));
    (cy as any)._mmHighlight = highlight;
    (cy as any)._mmClear = clearHl;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [nodes, edges]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.elements().removeClass("sel faded hl");
    if (selected) {
      const el = cy.getElementById(selected);
      if (el.length) {
        el.addClass("sel");
        (cy as any)._mmHighlight?.(selected);
      }
    }
  }, [selected, nodes, edges]);

  useImperativeHandle(ref, () => ({
    zoomIn: () => cyRef.current?.animate({ zoom: (cyRef.current?.zoom() || 1) * 1.3, center: { eles: cyRef.current!.elements() } } as any, { duration: 220 }),
    zoomOut: () => cyRef.current?.animate({ zoom: (cyRef.current?.zoom() || 1) / 1.3 } as any, { duration: 220 }),
    fit: () => cyRef.current?.animate({ fit: { eles: cyRef.current.elements(), padding: 40 } } as any, { duration: 320 }),
    focus: (id: string) => {
      const cy = cyRef.current;
      const el = cy?.getElementById(id);
      if (cy && el && el.length) cy.animate({ center: { eles: el }, zoom: Math.max(cy.zoom(), 1.1) } as any, { duration: 320 });
    },
  }));

  return <div ref={host} className="graph-canvas" role="img" aria-label={ariaLabel} />;
});
