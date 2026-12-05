import { Fragment, useMemo, useState } from "react";
import { get, type EventRow, type Evidence, type Fact } from "../api";
import { Icon } from "../icons";
import { fmtDate, fmtTs, scopeText, statusGroup, useAsync, useDebounced } from "../lib";
import { Link, useQueryParam } from "../router";
import { Empty, ErrorBox, FactRow, Loading, PageHead, Panel, Seg, SourceRef, StatusMark, Tabs } from "../ui";
import { useWorkspace } from "../workspace";

type TabId = "timeline" | "snapshot" | "history" | "audit";

interface Provenance {
  fact: Fact;
  sources: (Evidence & { role?: string })[];
  source_date: string | null;
  recorded_at: string;
  arbitration: { decision?: string; reason?: string; recommended_fact_id?: string | null } | null;
  conflicts: { conflict_id: string; status: string }[];
  related_history: Fact[];
  supersedes: Fact | null;
  superseded_by: Fact | null;
  status_history: { status: string; effective_at: string }[];
  events: EventRow[];
}

const EVENT_WORDS: Record<string, string> = {
  FACT_ASSERTED: "Fact recorded",
  FACT_SUPERSEDED: "Fact replaced",
  FACT_CONTESTED: "Recorded as contested",
  FACT_RETRACTED: "Fact retracted",
  FACT_CONFIRMED: "Fact confirmed",
  FACT_EXPIRED: "Fact expired",
  CONFLICT_OPENED: "Conflict opened",
  CONFLICT_EXPANDED: "Another claim joined the conflict",
  CONFLICT_MERGED: "Conflicts merged",
  CONFLICT_RESOLVED: "Conflict resolved",
  CONFLICT_DEFERRED: "Kept open for review",
  ENTITY_CREATED: "Entity created",
  ENTITY_ALIASED: "Alias added",
  EVIDENCE_ATTACHED: "Source attached",
  INGEST_REJECTED: "Claim rejected",
};
const eventWord = (t: string) => EVENT_WORDS[t] || t.charAt(0) + t.slice(1).toLowerCase().replace(/_/g, " ");

function cite(ev: Evidence): string {
  return ev.source_location && /^L\d/.test(ev.source_location) ? `${ev.source_uri}:${ev.source_location}` : ev.source_uri;
}

function FactTrace({ id, onClose }: { id: string; onClose: () => void }) {
  const st = useAsync(() => get<Provenance>(`/facts/${encodeURIComponent(id)}/provenance`), [id]);
  const [, setFact] = useQueryParam("fact");
  if (st.loading) return <Panel title="Trace"><Loading rows={6} /></Panel>;
  if (st.error) return <ErrorBox error={st.error} onRetry={st.reload} />;
  const p = st.data!;
  const f = p.fact;
  return (
    <div className="stack">
      <div className="row-between">
        <button className="btn btn-sm btn-quiet" onClick={onClose}>
          <Icon.Back /> Back to memory
        </button>
        <span className="t-small t-muted mono">{f.fact_id}</span>
      </div>
      <Panel title={<span>{f.subject_label} <span className="t-muted" style={{ fontWeight: 400 }}>{f.predicate_label}</span> {f.object_label}</span>} sub={f.statement || undefined}>
        <div className="grid-2-even">
          <dl className="kv">
            <dt>State</dt>
            <dd><StatusMark status={f.status} /></dd>
            <dt className="time-valid">True</dt>
            <dd className="time-valid">{fmtDate(f.valid_from)} → {fmtDate(f.valid_to)}</dd>
            <dt className="time-recorded">Recorded</dt>
            <dd className="time-recorded">{fmtTs(f.recorded_at)}</dd>
            {f.superseded_at ? (
              <>
                <dt className="time-recorded">Replaced</dt>
                <dd className="time-recorded">{fmtTs(f.superseded_at)}</dd>
              </>
            ) : null}
            <dt>Scope</dt>
            <dd>{scopeText(f.scope)}</dd>
          </dl>
          <dl className="kv">
            <dt>Confidence</dt>
            <dd>{f.confidence.toFixed(2)}</dd>
            <dt>Authority</dt>
            <dd>{f.authority.toFixed(2)}</dd>
            <dt>Version</dt>
            <dd>{f.version ?? 1}</dd>
            {p.arbitration?.decision ? (
              <>
                <dt>Decision</dt>
                <dd>
                  <b>{p.arbitration.decision}</b>
                  {p.arbitration.reason ? <div className="t-small t-soft">{p.arbitration.reason}</div> : null}
                </dd>
              </>
            ) : null}
          </dl>
        </div>
        {p.conflicts.some((c) => c.status === "open") ? (
          <div className="alert alert-warn" style={{ marginTop: 14 }}>
            <Icon.Conflict style={{ flex: "none", marginTop: 3 }} />
            <div style={{ flex: 1 }}>Another source disagrees with this fact. Both are kept until someone decides.</div>
            <Link to="/app/conflicts" className="btn btn-sm btn-secondary">Review</Link>
          </div>
        ) : null}
      </Panel>
      <div className="grid-2">
        <Panel title={`Sources · ${p.sources.length}`} tight>
          {p.sources.length ? (
            p.sources.map((s, i) => (
              <div className="evidence-item" key={s.evidence_id || i} style={i === 0 ? { borderTop: 0 } : undefined}>
                <div className="row-between">
                  <SourceRef src={cite(s)} />
                  <span className="tag">{s.trust_level || "reviewed"}</span>
                </div>
                <div className="t-small t-muted" style={{ marginTop: 4 }}>
                  {s.source_kind}
                  {s.source_date ? ` · written ${fmtDate(s.source_date)}` : ""}
                  {s.captured_at ? ` · captured ${fmtTs(s.captured_at)}` : ""}
                  {s.extractor ? ` · read by ${s.extractor}` : ""}
                </div>
                {s.excerpt ? <pre>{s.excerpt}</pre> : null}
                {s.content_hash ? <div className="t-small t-muted mono" style={{ marginTop: 6 }}>sha256 {s.content_hash.slice(0, 16)}…</div> : null}
              </div>
            ))
          ) : (
            <p className="t-small t-muted" style={{ padding: 18 }}>No sources. This shouldn't happen for a recorded fact.</p>
          )}
        </Panel>
        <Panel title="How it got here" sub="From the hash-chained ledger">
          <div className="tl">
            {p.events.map((e) => (
              <div className="tl-item" key={e.seq}>
                <div className="tl-date time-recorded">{fmtTs(e.recorded_at)}</div>
                <div>{eventWord(e.event_type)}</div>
                <div className="t-small t-muted">#{e.seq} · {e.actor || "system"}</div>
              </div>
            ))}
            {!p.events.length ? <p className="t-small t-muted">No events.</p> : null}
          </div>
        </Panel>
      </div>
      {p.related_history.length > 1 ? (
        <Panel title="Every version of this fact" sub="Same subject, relationship and scope, in the order they were true" tight>
          {p.related_history.map((h) => (
            <FactRow key={h.fact_id} fact={h} right={h.fact_id === f.fact_id ? <span className="tag tag-blue">this one</span> : <button className="btn btn-sm btn-quiet" onClick={() => setFact(h.fact_id)}>Trace</button>} />
          ))}
        </Panel>
      ) : null}
    </div>
  );
}

function TimelineTab({ entity }: { entity: string }) {
  const { projectId } = useWorkspace();
  const [axis, setAxis] = useState<"valid" | "transaction">("valid");
  const [subject, setSubject] = useState(entity);
  const ds = useDebounced(subject.trim(), 300);
  const [, setFact] = useQueryParam("fact");
  const st = useAsync(() => get<{ facts: Fact[]; total: number }>("/timeline", { project: projectId, axis, entity: ds || undefined, limit: 400 }), [projectId, axis, ds]);
  const groups = useMemo(() => {
    const out: { date: string; facts: Fact[] }[] = [];
    for (const f of st.data?.facts || []) {
      const d = ((axis === "valid" ? f.valid_from : f.recorded_at) || "").slice(0, 10);
      if (!out.length || out[out.length - 1].date !== d) out.push({ date: d, facts: [] });
      out[out.length - 1].facts.push(f);
    }
    return out;
  }, [st.data, axis]);
  return (
    <div className="grid-2">
      <Panel
        title={axis === "valid" ? <span className="time-valid">When it was true</span> : <span className="time-recorded">When it was recorded</span>}
        sub={st.data ? `${st.data.total} facts${st.data.total > st.data.facts.length ? `, showing the first ${st.data.facts.length}` : ""}` : undefined}
      >
        {st.loading ? (
          <Loading />
        ) : st.error ? (
          <ErrorBox error={st.error} onRetry={st.reload} />
        ) : groups.length ? (
          <div className="tl">
            {groups.map((g) => (
              <div key={g.date} style={{ marginBottom: 6 }}>
                {g.facts.map((f, i) => (
                  <div className={`tl-item is-${statusGroup(f.status)}`} key={f.fact_id}>
                    {i === 0 ? <div className={`tl-date ${axis === "valid" ? "time-valid" : "time-recorded"}`}>{fmtDate(g.date)}</div> : null}
                    <button className="neighbor" style={{ borderBottom: 0, padding: "2px 0", alignItems: "baseline", flexWrap: "wrap" }} onClick={() => setFact(f.fact_id)}>
                      <span className="lbl">
                        <b>{f.subject_label}</b> {f.predicate_label} <b>{f.object_label}</b>
                      </span>
                      <StatusMark status={f.status} />
                    </button>
                    <div className="t-small t-muted">
                      {axis === "valid" ? `recorded ${fmtTs(f.recorded_at)}` : `true from ${fmtDate(f.valid_from)}`} · {scopeText(f.scope)}
                    </div>
                  </div>
                ))}
              </div>
            ))}
          </div>
        ) : (
          <Empty title="Nothing on this timeline">{ds ? `No facts about “${ds}”.` : "Add knowledge to see it here."}</Empty>
        )}
      </Panel>
      <div className="stack" style={{ position: "sticky", top: 84 }}>
        <Panel title="Which clock">
          <div className="stack" style={{ gap: 12 }}>
            <Seg
              label="Time axis"
              value={axis}
              onChange={setAxis}
              items={[
                { id: "valid", label: "True in the world" },
                { id: "transaction", label: "Recorded" },
              ]}
            />
            <p className="t-small t-soft">
              MemoryMesh keeps two dates on every fact. <span className="time-valid">Valid time</span> is when it was true. <span className="time-recorded">Transaction time</span> is when MemoryMesh learned it. They differ when news arrives late.
            </p>
            <div className="field">
              <label htmlFor="tl-s">Only about</label>
              <input id="tl-s" className="input" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="backend, cache…" />
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}

function SnapshotTab() {
  const { projectId, project } = useWorkspace();
  const [date, setDate] = useQueryParam("date", project?.project_id === "atlas" ? "2026-10-13" : new Date().toISOString().slice(0, 10));
  const st = useAsync(() => get<{ as_of: Fact[]; as_known: Fact[] }>("/snapshot", { project: projectId, date }), [projectId, date], !!date);
  const asOfIds = new Set((st.data?.as_of || []).map((f) => f.fact_id));
  const knownIds = new Set((st.data?.as_known || []).map((f) => f.fact_id));
  return (
    <div className="stack">
      <div className="row" style={{ alignItems: "flex-end" }}>
        <div className="field" style={{ width: 220 }}>
          <label htmlFor="sn-d">Pick a date</label>
          <input id="sn-d" type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
        <p className="t-small t-soft" style={{ maxWidth: 560 }}>
          The left column is what we now know was true on that date. The right is what MemoryMesh had on record that day. Facts marked <b>late</b> were true but not yet known.
        </p>
      </div>
      {st.loading ? (
        <Loading />
      ) : st.error ? (
        <ErrorBox error={st.error} onRetry={st.reload} />
      ) : st.data ? (
        <div className="snap-cols">
          <Panel title={<span className="time-valid">True on {fmtDate(date)}</span>} sub={`${st.data.as_of.length} facts`} tight>
            {st.data.as_of.length ? (
              st.data.as_of.map((f) => <FactRow key={f.fact_id} fact={f} right={!knownIds.has(f.fact_id) ? <span className="tag tag-violet">late</span> : null} />)
            ) : (
              <p className="t-small t-muted" style={{ padding: 18 }}>Nothing was true yet.</p>
            )}
          </Panel>
          <Panel title={<span className="time-recorded">Known on {fmtDate(date)}</span>} sub={`${st.data.as_known.length} facts`} tight>
            {st.data.as_known.length ? (
              st.data.as_known.map((f) => <FactRow key={f.fact_id} fact={f} right={!asOfIds.has(f.fact_id) ? <span className="tag">since corrected</span> : null} />)
            ) : (
              <p className="t-small t-muted" style={{ padding: 18 }}>Nothing had been recorded yet.</p>
            )}
          </Panel>
        </div>
      ) : null}
    </div>
  );
}

function HistoryTab() {
  const { projectId } = useWorkspace();
  const [view, setView] = useState<"history" | "all">("history");
  const [, setFact] = useQueryParam("fact");
  const st = useAsync(() => get<{ facts: Fact[]; total: number }>("/facts", { project: projectId, view, limit: 300 }), [projectId, view]);
  return (
    <Panel
      title={view === "history" ? "Replaced, retracted and expired" : "Every fact"}
      sub={st.data ? `${st.data.total} facts${st.data.total > st.data.facts.length ? `, showing ${st.data.facts.length}` : ""}. Nothing is deleted.` : undefined}
      action={<Seg label="Which facts" value={view} onChange={setView} items={[{ id: "history", label: "History" }, { id: "all", label: "All" }]} />}
      tight
    >
      {st.loading ? (
        <Loading />
      ) : st.error ? (
        <div style={{ padding: 16 }}><ErrorBox error={st.error} onRetry={st.reload} /></div>
      ) : st.data?.facts.length ? (
        st.data.facts.map((f) => <FactRow key={f.fact_id} fact={f} onOpen={() => setFact(f.fact_id)} />)
      ) : (
        <Empty title="No history yet">When a fact is replaced or retracted, the old version stays here.</Empty>
      )}
    </Panel>
  );
}

function AuditTab() {
  const { projectId } = useWorkspace();
  const st = useAsync(() => get<{ chain_verified: boolean; chain_bad_seq: number | null; events: EventRow[] }>("/events", { project: projectId, limit: 200 }), [projectId]);
  const [open, setOpen] = useState<number | null>(null);
  if (st.loading) return <Loading />;
  if (st.error) return <ErrorBox error={st.error} onRetry={st.reload} />;
  const d = st.data!;
  return (
    <div className="stack">
      <div className={d.chain_verified ? "alert alert-ok" : "alert alert-error"}>
        {d.chain_verified ? <Icon.Check style={{ flex: "none", marginTop: 3 }} /> : <Icon.Alert style={{ flex: "none", marginTop: 3 }} />}
        <div>
          {d.chain_verified
            ? "Ledger verified. Every event's hash matches the one before it, so nothing has been edited after the fact."
            : `The ledger breaks at event #${d.chain_bad_seq}. Something changed the database outside MemoryMesh.`}
        </div>
        <button className="btn btn-sm btn-quiet" style={{ marginLeft: "auto" }} onClick={st.reload}>Check again</button>
      </div>
      <Panel title="Ledger" sub={`Latest ${d.events.length} events in this workspace`} tight>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th className="num">#</th>
                <th>Event</th>
                <th>By</th>
                <th>Recorded</th>
                <th>Hash</th>
              </tr>
            </thead>
            <tbody>
              {d.events.map((e) => (
                <Fragment key={e.seq}>
                  <tr onClick={() => setOpen(open === e.seq ? null : e.seq)} style={{ cursor: "pointer" }} aria-expanded={open === e.seq}>
                    <td className="num">{e.seq}</td>
                    <td>
                      {eventWord(e.event_type)}
                      <div className="t-small t-muted mono">{e.aggregate_type} {e.aggregate_id.slice(-10)}</div>
                    </td>
                    <td className="t-small">{e.actor || "system"}</td>
                    <td className="t-small time-recorded" style={{ whiteSpace: "nowrap" }}>{fmtTs(e.recorded_at)}</td>
                    <td className="mono t-small t-muted">{e.hash?.slice(0, 12)}</td>
                  </tr>
                  {open === e.seq ? (
                    <tr>
                      <td colSpan={5} style={{ background: "var(--paper-2)" }}>
                        <pre className="mono" style={{ fontSize: 12, whiteSpace: "pre-wrap", margin: 0, maxHeight: 260, overflow: "auto" }}>{JSON.stringify(e.payload, null, 2)}</pre>
                        <div className="t-small t-muted mono" style={{ marginTop: 6 }}>prev {e.prev_hash?.slice(0, 24) || "—"} · hash {e.hash?.slice(0, 24)}</div>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

export function MemoryPage() {
  const { projectId } = useWorkspace();
  const [tabP, setTab] = useQueryParam("tab", "timeline");
  const [fact, setFact] = useQueryParam("fact");
  const [entity] = useQueryParam("entity");
  const ent = useAsync(() => get<{ entity: { label: string } }>(`/entities/${encodeURIComponent(entity)}/provenance`, { project: projectId }), [entity, projectId], !!entity);
  const tab = (["timeline", "snapshot", "history", "audit"].includes(tabP) ? tabP : "timeline") as TabId;
  return (
    <>
      <PageHead title="Memory" intro="What was true, when we learned it, and every change since. Facts are never overwritten, only replaced and kept." />
      {fact ? (
        <FactTrace id={fact} onClose={() => setFact("")} />
      ) : (
        <>
          <Tabs<TabId>
            label="Memory views"
            value={tab}
            onChange={(v) => setTab(v === "timeline" ? "" : v)}
            items={[
              { id: "timeline", label: "Timeline" },
              { id: "snapshot", label: "True vs known" },
              { id: "history", label: "History" },
              { id: "audit", label: "Audit log" },
            ]}
          />
          {tab === "timeline" ? (
            entity && ent.loading ? <Loading /> : <TimelineTab key={ent.data?.entity.label || ""} entity={ent.data?.entity.label || ""} />
          ) : tab === "snapshot" ? (
            <SnapshotTab />
          ) : tab === "history" ? (
            <HistoryTab />
          ) : (
            <AuditTab />
          )}
        </>
      )}
    </>
  );
}
