import { useMemo, useRef, useState } from "react";
import { get, graphExportUrl, type CyEdge, type CyNode, type Fact, type GraphData } from "../api";
import { GraphCanvas, typeStyle, type GraphHandle } from "../GraphCanvas";
import { Icon } from "../icons";
import { fmtDate, fmtNum, fmtTs, scopeText, shortLabel, useAsync, useDebounced } from "../lib";
import { Link, useQueryParam } from "../router";
import { Empty, ErrorBox, Loading, PageHead, Seg, SourceRef, StatusMark } from "../ui";
import { useWorkspace } from "../workspace";

type Mode = "current" | "as_of" | "as_known";

interface EntityProv {
  entity: { entity_id: string; label: string; entity_type: string; created_at: string; aliases: { alias: string }[] };
  current_facts: Fact[];
  historical_facts: Fact[];
  conflicts: { conflict_id: string; status: string }[];
}

function citeOf(f: { evidence?: Fact["evidence"]; sources?: string[] }): string | null {
  const ev = f.evidence?.[0];
  if (ev) return ev.source_location && /^L\d/.test(ev.source_location) ? `${ev.source_uri}:${ev.source_location}` : ev.source_uri;
  return f.sources?.[0] || null;
}

function NodeInspector({ node, edges, nodesById, onPick, onFocus }: { node: CyNode; edges: CyEdge[]; nodesById: Map<string, CyNode>; onPick: (id: string) => void; onFocus: (id: string) => void }) {
  const { projectId } = useWorkspace();
  const prov = useAsync(() => get<EntityProv>(`/entities/${encodeURIComponent(node.data.id)}/provenance`, { project: projectId }), [node.data.id, projectId]);
  const links = edges.filter((e) => e.data.source === node.data.id || e.data.target === node.data.id);
  return (
    <>
      <div className="inspector-head">
        <div className="t-small t-muted" style={{ marginBottom: 4 }}>{node.data.type}</div>
        <div className="t-h3" style={{ overflowWrap: "anywhere" }}>{node.data.label}</div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn btn-sm btn-secondary" onClick={() => onFocus(node.data.id)}>
            Focus here
          </button>
          <Link to={`/app/memory?entity=${encodeURIComponent(node.data.id)}`} className="btn btn-sm btn-quiet">
            <Icon.Clock /> History
          </Link>
        </div>
      </div>
      <div className="inspector-body">
        <dl className="kv">
          <dt>State</dt>
          <dd>{node.data.contested ? <StatusMark status="contested" /> : node.data.historical ? <StatusMark status="superseded" /> : <StatusMark status="asserted" />}</dd>
          <dt>Facts</dt>
          <dd>{fmtNum(node.data.fact_count)}</dd>
          {prov.data ? (
            <>
              <dt>First seen</dt>
              <dd className="time-recorded">{fmtTs(prov.data.entity.created_at)}</dd>
            </>
          ) : null}
          {prov.data?.entity.aliases.length ? (
            <>
              <dt>Also called</dt>
              <dd>{prov.data.entity.aliases.slice(0, 4).map((a) => a.alias).join(", ")}</dd>
            </>
          ) : null}
        </dl>
        <div>
          <h4>Linked in this view · {links.length}</h4>
          {links.length ? (
            <div>
              {links.slice(0, 40).map((e) => {
                const out = e.data.source === node.data.id;
                const other = nodesById.get(out ? e.data.target : e.data.source);
                return (
                  <button key={e.data.id} className="neighbor" onClick={() => other && onPick(other.data.id)}>
                    <span className="rel" style={{ minWidth: 86 }}>{out ? e.data.relation : `← ${e.data.relation}`}</span>
                    <span className="lbl" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{other ? shortLabel(other.data.label, 36) : "—"}</span>
                    {e.data.contested ? <span className="tag tag-amber" style={{ marginLeft: "auto" }}>contested</span> : null}
                  </button>
                );
              })}
              {links.length > 40 ? <p className="t-small t-muted" style={{ marginTop: 6 }}>{links.length - 40} more. Focus here to see them all.</p> : null}
            </div>
          ) : (
            <p className="t-small t-muted">No links shown. Double-click the node or focus on it to load its neighbours.</p>
          )}
        </div>
        <div>
          <h4>Sources</h4>
          {prov.loading ? (
            <Loading rows={3} />
          ) : prov.error ? (
            <ErrorBox error={prov.error} onRetry={prov.reload} />
          ) : (
            <ul className="list-plain">
              {(prov.data?.current_facts || []).slice(0, 12).map((f) => {
                const ref = citeOf(f);
                return (
                  <li key={f.fact_id}>
                    <div>
                      <span className="t-muted">{f.subject_label === node.data.label ? "" : `${shortLabel(f.subject_label, 30)} `}</span>
                      {f.predicate_label} <b>{f.subject_label === node.data.label ? shortLabel(f.object_label, 40) : ""}</b>
                    </div>
                    <div className="fact-meta" style={{ marginTop: 4 }}>
                      <span className="time-valid">from {fmtDate(f.valid_from)}</span>
                      {ref ? <SourceRef src={ref} /> : <span className="t-muted">no source</span>}
                    </div>
                  </li>
                );
              })}
              {prov.data && !prov.data.current_facts.length ? <li className="t-muted">No current facts.</li> : null}
            </ul>
          )}
          {prov.data?.historical_facts.length ? (
            <p className="t-small t-muted" style={{ marginTop: 8 }}>
              Plus {prov.data.historical_facts.length} earlier facts, kept as history.
            </p>
          ) : null}
          {prov.data?.conflicts.some((c) => c.status === "open") ? (
            <Link to="/app/conflicts" className="btn btn-sm btn-secondary" style={{ marginTop: 10 }}>
              Review the open conflict
            </Link>
          ) : null}
        </div>
      </div>
    </>
  );
}

function EdgeInspector({ edge, nodesById, onPick }: { edge: CyEdge; nodesById: Map<string, CyNode>; onPick: (id: string) => void }) {
  const d = edge.data;
  const src = nodesById.get(d.source);
  const tgt = nodesById.get(d.target);
  return (
    <>
      <div className="inspector-head">
        <div className="t-small t-muted" style={{ marginBottom: 4 }}>Relationship</div>
        <div className="t-h3">
          <button className="srcref plain" style={{ font: "inherit", border: 0, background: "none", cursor: "pointer", padding: 0 }} onClick={() => src && onPick(src.data.id)}>
            {src ? shortLabel(src.data.label, 30) : d.source}
          </button>{" "}
          <span className="t-muted" style={{ fontWeight: 400 }}>{d.relation}</span>{" "}
          <button className="srcref plain" style={{ font: "inherit", border: 0, background: "none", cursor: "pointer", padding: 0 }} onClick={() => tgt && onPick(tgt.data.id)}>
            {tgt ? shortLabel(tgt.data.label, 30) : d.target}
          </button>
        </div>
      </div>
      <div className="inspector-body">
        {d.statement ? <p className="t-small t-soft">{d.statement}</p> : null}
        <dl className="kv">
          <dt>State</dt>
          <dd><StatusMark status={d.status} /></dd>
          <dt className="time-valid">True</dt>
          <dd className="time-valid">{fmtDate(d.valid_from)} → {fmtDate(d.valid_to)}</dd>
          <dt className="time-recorded">Recorded</dt>
          <dd className="time-recorded">{fmtTs(d.recorded_at)}</dd>
          <dt>Confidence</dt>
          <dd>{d.confidence?.toFixed(2)}</dd>
          {d.scope ? (
            <>
              <dt>Scope</dt>
              <dd>{typeof d.scope === "string" ? d.scope : scopeText(d.scope)}</dd>
            </>
          ) : null}
        </dl>
        <div>
          <h4>Evidence</h4>
          {d.evidence?.length ? (
            <ul className="list-plain">
              {d.evidence.map((ev, i) => (
                <li key={i}>
                  <SourceRef src={ev.source_location && /^L\d/.test(ev.source_location) ? `${ev.source_uri}:${ev.source_location}` : ev.source_uri} />
                  <div className="t-small t-muted" style={{ marginTop: 3 }}>
                    {ev.source_kind} · {ev.trust_level || "reviewed"}
                    {ev.source_date ? ` · ${fmtDate(ev.source_date)}` : ""}
                  </div>
                  {ev.excerpt ? <div className="t-small" style={{ marginTop: 4, fontStyle: "italic" }}>{ev.excerpt}</div> : null}
                </li>
              ))}
            </ul>
          ) : d.sources?.length ? (
            <ul className="list-plain">
              {d.sources.map((s) => (
                <li key={s}><SourceRef src={s} /></li>
              ))}
            </ul>
          ) : (
            <p className="t-small t-muted">No source attached.</p>
          )}
        </div>
        <div className="row">
          <Link to={`/app/memory?fact=${encodeURIComponent(d.id)}`} className="btn btn-sm btn-secondary">Trace this fact</Link>
          {d.conflict_id ? <Link to="/app/conflicts" className="btn btn-sm btn-quiet">See the conflict</Link> : null}
        </div>
      </div>
    </>
  );
}

function FocusSearch({ onPick }: { onPick: (id: string, label: string) => void }) {
  const { projectId } = useWorkspace();
  const [q, setQ] = useState("");
  const dq = useDebounced(q.trim(), 220);
  const res = useAsync(() => get<{ entities: { entity_id: string; label: string; entity_type: string; degree: number }[] }>("/entities/search", { project: projectId, q: dq }), [projectId, dq], !!dq);
  return (
    <div className="field" style={{ position: "relative" }}>
      <label htmlFor="g-focus">Find a node</label>
      <input id="g-focus" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name of a module, class, service…" autoComplete="off" />
      {dq && res.data ? (
        <div className="menu" style={{ position: "static", marginTop: 4, boxShadow: "none", border: "1px solid var(--line)" }} role="listbox">
          {res.data.entities.length ? (
            res.data.entities.map((e) => (
              <button
                key={e.entity_id}
                role="option"
                aria-selected={false}
                className="menu-item"
                onClick={() => {
                  onPick(e.entity_id, e.label);
                  setQ("");
                }}
              >
                <span style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{shortLabel(e.label, 44)}</div>
                  <div className="meta">{e.entity_type} · {e.degree} facts</div>
                </span>
              </button>
            ))
          ) : (
            <div className="menu-item t-muted">No matches</div>
          )}
        </div>
      ) : null}
    </div>
  );
}

const TODAY = new Date().toISOString().slice(0, 10);

export function GraphPage() {
  const { projectId, project } = useWorkspace();
  const isRepo = project?.kind === "repository";
  const [mode, setMode] = useQueryParam("mode", "current");
  const [date, setDate] = useQueryParam("date", "");
  const [status, setStatus] = useQueryParam("status", "current");
  const [focus, setFocus] = useQueryParam("focus", "");
  const [hops, setHops] = useQueryParam("hops", "2");
  const [path, setPath] = useQueryParam("path", "");
  const [typesP, setTypes] = useQueryParam("types", "");
  const [predsP, setPreds] = useQueryParam("predicates", "");
  const [maxP, setMax] = useQueryParam("max", "");
  const [contested, setContested] = useQueryParam("contested", "1");
  const [pathDraft, setPathDraft] = useState(path);
  const [sel, setSel] = useState<{ kind: "node" | "edge"; id: string } | null>(null);
  const canvas = useRef<GraphHandle>(null);

  const maxNodes = Number(maxP) || (isRepo ? 160 : 120);
  const types = typesP ? typesP.split(",") : [];
  const preds = predsP ? predsP.split(",") : [];
  const m = (["current", "as_of", "as_known"].includes(mode) ? mode : "current") as Mode;
  const effDate = date || TODAY;

  const params = {
    project: projectId,
    mode: m,
    date: m === "current" ? undefined : effDate,
    status: m === "current" ? status : "current",
    focus: focus || undefined,
    hops: focus ? hops : undefined,
    path: path || undefined,
    types: typesP || undefined,
    predicates: predsP || undefined,
    contested: contested === "0" ? "false" : undefined,
    max_nodes: maxNodes,
  };
  const graph = useAsync(() => get<GraphData>("/graph", params), [JSON.stringify(params)]);
  const nodes = graph.data?.nodes || [];
  const edges = graph.data?.edges || [];
  const nodesById = useMemo(() => new Map(nodes.map((n) => [n.data.id, n])), [nodes]);
  const selNode = sel?.kind === "node" ? nodesById.get(sel.id) : undefined;
  const selEdge = sel?.kind === "edge" ? edges.find((e) => e.data.id === sel.id) : undefined;
  const focusLabel = focus ? nodesById.get(focus)?.data.label || focus : "";

  const toggleIn = (list: string[], v: string, set: (s: string) => void) => {
    const next = list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
    set(next.join(","));
    setSel(null);
  };
  const doFocus = (id: string) => {
    setFocus(id);
    setSel({ kind: "node", id });
  };
  const reset = () => {
    window.history.replaceState(null, "", "/app/graph");
    window.dispatchEvent(new PopStateEvent("popstate"));
    setPathDraft("");
    setSel(null);
  };

  const exportParams = { ...params };
  const anyFilter = focus || path || typesP || predsP || m !== "current" || status !== "current" || contested === "0" || maxP;

  return (
    <>
      <PageHead
        title="Graph"
        intro={isRepo ? "Modules, classes, functions and the links between them, each one traced to a file and line." : "Services, technologies and decisions, and how they relate. Contested links are dashed; history is dotted."}
        actions={
          <a className="btn btn-secondary" href={graphExportUrl(exportParams)} download>
            <Icon.Download /> Export this view
          </a>
        }
      />
      <div className="graph-layout">
        <aside className="graph-side" aria-label="Graph filters">
          <div>
            <h3>Time</h3>
            <Seg<Mode>
              label="Point in time"
              value={m}
              onChange={(v) => {
                setMode(v === "current" ? "" : v);
                setSel(null);
              }}
              items={[
                { id: "current", label: "Now" },
                { id: "as_of", label: "True on" },
                { id: "as_known", label: "Known on" },
              ]}
            />
            {m !== "current" ? (
              <div className="field" style={{ marginTop: 10 }}>
                <label htmlFor="g-date" className={m === "as_of" ? "time-valid" : "time-recorded"}>
                  {m === "as_of" ? "What was true in the world on" : "What MemoryMesh had recorded by"}
                </label>
                <input id="g-date" type="date" className="input" value={effDate} onChange={(e) => setDate(e.target.value)} />
              </div>
            ) : (
              <div className="field" style={{ marginTop: 10 }}>
                <label htmlFor="g-status">Show</label>
                <select id="g-status" className="select" value={status} onChange={(e) => setStatus(e.target.value === "current" ? "" : e.target.value)}>
                  <option value="current">Current facts</option>
                  <option value="all">Current and history</option>
                  <option value="historical">History only</option>
                  <option value="contested">Contested only</option>
                  <option value="superseded">Superseded only</option>
                  <option value="retracted">Retracted only</option>
                </select>
              </div>
            )}
            <label className="check" style={{ marginTop: 10 }}>
              <input type="checkbox" checked={contested !== "0"} onChange={(e) => setContested(e.target.checked ? "" : "0")} /> Include contested facts
            </label>
          </div>
          <div>
            <h3>Focus</h3>
            {focus ? (
              <div className="inset" style={{ padding: "10px 12px" }}>
                <div className="row-between">
                  <b style={{ overflowWrap: "anywhere", fontSize: 13 }}>{shortLabel(focusLabel, 40)}</b>
                  <button className="btn btn-sm btn-quiet" onClick={() => setFocus("")} aria-label="Clear focus">
                    <Icon.Close />
                  </button>
                </div>
                <div className="field" style={{ marginTop: 8 }}>
                  <label htmlFor="g-hops">Steps out · {hops}</label>
                  <input id="g-hops" type="range" min={1} max={4} value={hops} onChange={(e) => setHops(e.target.value)} />
                </div>
              </div>
            ) : (
              <FocusSearch onPick={(id) => doFocus(id)} />
            )}
          </div>
          {isRepo ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setPath(pathDraft.trim());
              }}
              className="field"
            >
              <label htmlFor="g-path">Only files under</label>
              <div className="row" style={{ flexWrap: "nowrap", gap: 6 }}>
                <input id="g-path" className="input mono" style={{ height: 34 }} value={pathDraft} onChange={(e) => setPathDraft(e.target.value)} placeholder="src/auth" />
                <button className="btn btn-sm btn-secondary" type="submit">Apply</button>
              </div>
            </form>
          ) : null}
          <div className="field">
            <label htmlFor="g-max">Most nodes · {maxNodes}</label>
            <input id="g-max" type="range" min={30} max={600} step={10} value={maxNodes} onChange={(e) => setMax(e.target.value)} />
            <span className="hint">Larger views take longer to lay out.</span>
          </div>
          {graph.data?.entity_types.length ? (
            <div>
              <h3>Node types</h3>
              <div className="chips">
                {graph.data.entity_types.slice(0, 16).map((t) => (
                  <button key={t.type} className="chip" aria-pressed={types.includes(t.type)} onClick={() => toggleIn(types, t.type, setTypes)}>
                    <span style={{ width: 8, height: 8, borderRadius: 4, background: typeStyle(t.type).bg, border: `1px solid ${typeStyle(t.type).border}`, display: "inline-block" }} />
                    {t.type} <span className="count">{fmtNum(t.count)}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
          {graph.data?.predicates.length ? (
            <div>
              <h3>Relationships</h3>
              <div className="chips">
                {graph.data.predicates.slice(0, 16).map((p) => (
                  <button key={p.predicate} className="chip" aria-pressed={preds.includes(p.predicate)} onClick={() => toggleIn(preds, p.predicate, setPreds)}>
                    {p.predicate.replace(/_/g, " ")} <span className="count">{fmtNum(p.count)}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
          {anyFilter ? (
            <button className="btn btn-sm btn-quiet" onClick={reset} style={{ alignSelf: "flex-start" }}>
              Reset filters
            </button>
          ) : null}
        </aside>

        <div className="graph-stage">
          <div className="graph-toolbar">
            <span className="graph-count" aria-live="polite">
              {graph.loading ? "Loading…" : `${fmtNum(nodes.length)} of ${fmtNum(graph.data?.total_nodes)} nodes · ${fmtNum(edges.length)} links${graph.data?.truncated ? " · trimmed" : ""}`}
            </span>
            <div className="group" role="group" aria-label="Zoom">
              <button onClick={() => canvas.current?.zoomIn()} aria-label="Zoom in" title="Zoom in"><Icon.ZoomIn /></button>
              <button onClick={() => canvas.current?.zoomOut()} aria-label="Zoom out" title="Zoom out"><Icon.ZoomOut /></button>
              <button onClick={() => canvas.current?.fit()} aria-label="Fit to view" title="Fit to view"><Icon.Fit /></button>
            </div>
          </div>
          {graph.error ? (
            <div style={{ position: "absolute", inset: 60, zIndex: 3 }}>
              <ErrorBox error={graph.error} onRetry={graph.reload} />
            </div>
          ) : graph.loading && !graph.data ? (
            <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center" }}>
              <span className="spinner" aria-label="Loading graph" />
            </div>
          ) : nodes.length ? (
            <GraphCanvas
              ref={canvas}
              nodes={nodes}
              edges={edges}
              selected={sel?.id}
              onSelect={setSel}
              onExpand={doFocus}
              ariaLabel={`Knowledge graph with ${nodes.length} nodes and ${edges.length} links. Use the filters and the inspector to explore it.`}
            />
          ) : (
            <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", padding: 24 }}>
              <Empty title="Nothing matches these filters" action={anyFilter ? <button className="btn btn-secondary" onClick={reset}>Reset filters</button> : <Link to="/app/ingest" className="btn btn-primary">Add to memory</Link>}>
                {m !== "current" ? "Nothing was recorded for that date. Try a later one." : "Widen the filters or add knowledge."}
              </Empty>
            </div>
          )}
          {graph.data?.truncated ? (
            <div className="graph-legend" style={{ left: "auto", right: 12, bottom: 12, maxWidth: 280 }}>
              Showing the best-connected {fmtNum(nodes.length)} of {fmtNum(graph.data.total_nodes)}. Focus on a node or filter to see the rest.
            </div>
          ) : null}
          <div className="graph-legend">
            <span className="legend-line"><i /> current</span>
            <span className="legend-line"><i className="contested" /> contested</span>
            <span className="legend-line"><i className="history" /> history</span>
            <span className="t-muted">Double-click a node to focus</span>
          </div>
        </div>

        <aside className="inspector" aria-label="Inspector">
          {selNode ? (
            <NodeInspector key={selNode.data.id} node={selNode} edges={edges} nodesById={nodesById} onPick={(id) => { setSel({ kind: "node", id }); canvas.current?.focus(id); }} onFocus={doFocus} />
          ) : selEdge ? (
            <EdgeInspector edge={selEdge} nodesById={nodesById} onPick={(id) => { setSel({ kind: "node", id }); canvas.current?.focus(id); }} />
          ) : (
            <div className="inspector-body">
              <h4>Inspector</h4>
              <p className="t-small t-soft">Select a node to see its links and sources. Select a link to see when it was true, when it was recorded, and the evidence behind it.</p>
              {graph.data ? (
                <dl className="kv">
                  <dt>In memory</dt>
                  <dd>{fmtNum(graph.data.total_nodes)} nodes · {fmtNum(graph.data.total_edges)} links</dd>
                  <dt>View</dt>
                  <dd>{m === "current" ? (status === "current" ? "Current facts" : status) : `${m === "as_of" ? "True on" : "Known on"} ${fmtDate(effDate)}`}</dd>
                </dl>
              ) : null}
            </div>
          )}
        </aside>
      </div>
    </>
  );
}
