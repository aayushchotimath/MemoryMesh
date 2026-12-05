import { useState } from "react";
import { get, post, type Conflict, type ConflictMember } from "../api";
import { Icon } from "../icons";
import { ago, fmtDate, fmtTs, scopeText, useAsync } from "../lib";
import { Link, useQueryParam } from "../router";
import { Bar, Empty, ErrorBox, Loading, PageHead, SourceRef, StatusMark, Tabs } from "../ui";
import { useWorkspace } from "../workspace";

type TabId = "open" | "closed";

const FACTOR_WORDS: Record<string, string> = {
  authority: "Source authority",
  recency: "Recency",
  confidence: "Confidence",
  corroboration: "Corroboration",
  specificity: "Specific scope",
};

const DECISION_WORDS: Record<string, string> = {
  CONFLICT_OPENED: "Opened",
  CONFLICT_EXPANDED: "Another claim joined",
  CONFLICT_MERGED: "Merged with another conflict",
  CONFLICT_RESOLVED: "Resolved",
  CONFLICT_DEFERRED: "Kept open",
};

function cite(m: ConflictMember): string | null {
  const ev = m.evidence?.[0];
  if (!ev) return m.sources?.[0] || null;
  return ev.source_location && /^L\d/.test(ev.source_location) ? `${ev.source_uri}:${ev.source_location}` : ev.source_uri;
}

function ClaimCol({ m, picked, winner, onPick, disabled }: { m: ConflictMember; picked: boolean; winner: boolean; onPick: () => void; disabled: boolean }) {
  const ev = m.evidence?.[0];
  const ref = cite(m);
  const comps = m.arbitration_components || {};
  return (
    <div
      className={`claim${picked ? " is-picked" : ""}${winner ? " is-winner" : ""}`}
      role={disabled ? undefined : "radio"}
      aria-checked={disabled ? undefined : picked}
      tabIndex={disabled ? -1 : 0}
      onClick={disabled ? undefined : onPick}
      onKeyDown={(e) => {
        if (!disabled && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          onPick();
        }
      }}
      style={disabled ? { cursor: "default" } : undefined}
    >
      <div className="row-between">
        <StatusMark status={m.status} />
        <div className="row" style={{ gap: 6 }}>
          {m.recommended ? <span className="tag tag-blue">recommended</span> : null}
          {winner ? <span className="tag tag-green">kept</span> : null}
        </div>
      </div>
      <div className="value">{m.object_label}</div>
      {ev?.excerpt ? <div className="quote">{ev.excerpt}</div> : m.statement ? <div className="quote">{m.statement}</div> : null}
      <dl className="kv" style={{ gridTemplateColumns: "84px minmax(0,1fr)" }}>
        <dt>Source</dt>
        <dd>{ref ? <SourceRef src={ref} /> : <span className="t-muted">none</span>}</dd>
        <dt>Trust</dt>
        <dd>{ev?.trust_level || "—"}{m.evidence_count > 1 ? ` · ${m.evidence_count} sources` : ""}</dd>
        <dt className="time-valid">True from</dt>
        <dd className="time-valid">{fmtDate(m.valid_from)}</dd>
        <dt className="time-recorded">Recorded</dt>
        <dd className="time-recorded">{fmtTs(m.recorded_at)}</dd>
      </dl>
      {Object.keys(comps).length ? (
        <div className="bars">
          {Object.entries(comps).map(([k, v]) => (
            <Bar key={k} label={FACTOR_WORDS[k] || k} value={v} color={m.recommended ? "var(--blue)" : "var(--ink-3)"} />
          ))}
          {m.arbitration_score != null ? (
            <div className="row-between t-small" style={{ marginTop: 4 }}>
              <span className="t-muted">Weighted score</span>
              <b>{m.arbitration_score.toFixed(2)}</b>
            </div>
          ) : null}
        </div>
      ) : null}
      {!disabled ? (
        <div className="t-small" style={{ color: picked ? "var(--blue)" : "var(--ink-3)", fontWeight: picked ? 700 : 400 }}>
          {picked ? "Selected to keep" : "Select to keep this"}
        </div>
      ) : null}
    </div>
  );
}

function ConflictCard({ c, onChanged }: { c: Conflict; onChanged: () => void }) {
  const { refresh, toast } = useWorkspace();
  const open = c.status === "open";
  const [picked, setPicked] = useState<string>(c.recommended_fact_id || "");
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState<"" | "resolve" | "defer">("");
  const [err, setErr] = useState<string | null>(null);
  const [showLog, setShowLog] = useState(false);
  const pickedMember = c.members.find((m) => m.fact_id === picked);

  const act = async (kind: "resolve" | "defer") => {
    setBusy(kind);
    setErr(null);
    try {
      if (kind === "resolve") {
        await post(`/conflicts/${encodeURIComponent(c.conflict_id)}/resolve`, { winner_fact_id: picked, rationale: why });
        toast(`Kept “${pickedMember?.object_label}”. The other claims are retracted and kept as history.`);
      } else {
        await post(`/conflicts/${encodeURIComponent(c.conflict_id)}/defer`, { rationale: why });
        toast("Kept open. The decision is in the ledger.");
      }
      setWhy("");
      await refresh();
      onChanged();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  return (
    <section className="panel" aria-label={`Conflict about ${c.subject_label} ${c.predicate_label}`}>
      <div className="panel-head">
        <div>
          <h2>
            {c.subject_label} <span className="t-muted" style={{ fontWeight: 400 }}>{c.predicate_label}</span>
          </h2>
          <div className="sub">
            {c.members.length} claims · {scopeText(c.scope)} · opened {ago(c.opened_at)}
            {c.deferred?.count ? ` · kept open ${c.deferred.count}×` : ""}
          </div>
        </div>
        <span className={open ? "tag tag-amber" : "tag tag-green"}>{open ? `${c.severity} · open` : c.resolution_method === "human" ? "resolved by a person" : "resolved"}</span>
      </div>
      <div className="versus" style={{ ["--n" as string]: Math.min(c.members.length, 3) }} role={open ? "radiogroup" : undefined} aria-label="Claims">
        {c.members.map((m) => (
          <ClaimCol key={m.fact_id} m={m} picked={open && picked === m.fact_id} winner={!open && c.winner_fact_id === m.fact_id} onPick={() => setPicked(m.fact_id)} disabled={!open} />
        ))}
      </div>
      {c.suggestion?.reason ? (
        <div className="rec">
          <Icon.Layers style={{ flex: "none", marginTop: 3, color: "var(--blue)" }} />
          <div>
            <b>{open ? "Recommendation" : "What MemoryMesh suggested"}</b>
            <div className="t-soft">{c.suggestion.reason}</div>
            {c.suggestion.margin != null ? <div className="t-small t-muted" style={{ marginTop: 4 }}>Score margin {c.suggestion.margin.toFixed(2)}. Close calls are left to a person.</div> : null}
          </div>
        </div>
      ) : null}
      {open ? (
        <div className="decide">
          <div className="field">
            <label htmlFor={`why-${c.conflict_id}`}>Why (recorded in the ledger)</label>
            <input id={`why-${c.conflict_id}`} className="input" value={why} onChange={(e) => setWhy(e.target.value)} placeholder="e.g. ADR-012 supersedes ADR-001; checked with the platform team" />
          </div>
          {err ? <ErrorBox error={err} /> : null}
          <div className="row">
            <button className="btn btn-primary" disabled={!picked || !!busy} onClick={() => act("resolve")}>
              {busy === "resolve" ? <span className="spinner" /> : null}
              {pickedMember ? `Keep “${pickedMember.object_label}”` : "Select a claim to keep"}
            </button>
            <button className="btn btn-secondary" disabled={!!busy} onClick={() => act("defer")}>
              {busy === "defer" ? <span className="spinner" /> : null} Keep it open
            </button>
            <span className="t-small t-muted">Nothing is deleted. The other claims become history.</span>
          </div>
        </div>
      ) : (
        <div className="decide">
          <div className="t-small">
            Resolved {fmtTs(c.resolved_at)}
            {c.resolution_rationale ? <> · “{c.resolution_rationale}”</> : null}
          </div>
        </div>
      )}
      {c.decision_history.length ? (
        <div className="evidence-item">
          <button className="btn btn-sm btn-quiet" style={{ padding: 0, height: "auto" }} onClick={() => setShowLog((s) => !s)} aria-expanded={showLog}>
            <Icon.ChevronRight style={{ transform: showLog ? "rotate(90deg)" : "none", transition: "transform 160ms var(--ease)" }} />
            Decision history · {c.decision_history.length}
          </button>
          {showLog ? (
            <div className="tl" style={{ marginTop: 12 }}>
              {c.decision_history.map((e) => (
                <div className="tl-item" key={e.seq}>
                  <div className="tl-date time-recorded">{fmtTs(e.recorded_at)}</div>
                  <div>
                    {DECISION_WORDS[e.event_type] || e.event_type} <span className="t-muted">by {e.actor || "system"}</span>
                  </div>
                  {e.payload?.rationale ? <div className="t-small t-soft">“{e.payload.rationale}”</div> : null}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

export function ConflictsPage() {
  const { projectId, project } = useWorkspace();
  const [tabP, setTab] = useQueryParam("tab", "open");
  const tab = (tabP === "closed" ? "closed" : "open") as TabId;
  const st = useAsync(() => get<{ conflicts: Conflict[] }>("/conflicts", { project: projectId, status: tab }), [projectId, tab]);
  const list = st.data?.conflicts || [];
  return (
    <>
      <PageHead
        title="Conflicts"
        intro="When two sources disagree, MemoryMesh keeps both and asks. Compare the claims, check the recommendation, and decide. Every decision is logged."
      />
      <Tabs<TabId>
        label="Conflict status"
        value={tab}
        onChange={(v) => setTab(v === "open" ? "" : v)}
        items={[
          { id: "open", label: `Open${project ? ` · ${project.stats.conflicts_open}` : ""}` },
          { id: "closed", label: `Resolved${project ? ` · ${project.stats.conflicts_resolved}` : ""}` },
        ]}
      />
      {st.loading ? (
        <Loading rows={6} />
      ) : st.error ? (
        <ErrorBox error={st.error} onRetry={st.reload} />
      ) : list.length ? (
        <div className="stack">
          {list.map((c) => (
            <ConflictCard key={c.conflict_id} c={c} onChanged={st.reload} />
          ))}
        </div>
      ) : tab === "open" ? (
        <Empty
          title="No open conflicts"
          action={
            <div className="row" style={{ justifyContent: "center" }}>
              <button className="btn btn-secondary" onClick={() => setTab("closed")}>See resolved conflicts</button>
              <Link to="/app/ingest?tab=claim" className="btn btn-quiet">Add a claim</Link>
            </div>
          }
        >
          Every current fact agrees with the others. A conflict opens when a new source contradicts a current fact.
        </Empty>
      ) : (
        <Empty title="Nothing resolved yet">Resolved conflicts and their rationale will appear here.</Empty>
      )}
    </>
  );
}
