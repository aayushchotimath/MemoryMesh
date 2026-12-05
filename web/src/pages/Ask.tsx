import { useEffect, useRef, useState, type FormEvent } from "react";
import { get, post, type Fact, type Snapshot } from "../api";
import { Icon } from "../icons";
import { fmtDate, fmtTs, short, useAsync } from "../lib";
import { Link, useQueryParam } from "../router";
import { Empty, ErrorBox, FactRow, Loading, Markdown, PageHead, Panel, Seg, SourceRef, Tabs } from "../ui";
import { useWorkspace } from "../workspace";

type Mode = "ask" | "impact" | "compare";
type Time = "now" | "as_of" | "as_known";

interface Chunk {
  chunk_id: string;
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string | null;
  chunk_kind: string;
  language: string;
  score: number;
}
interface Answer {
  question: string;
  answer: string;
  kind: "repository" | "knowledge";
  facts: Fact[];
  chunks?: Chunk[];
  used_llm?: boolean;
  provider?: string;
  fallback_reason?: string | null;
  insufficient_evidence?: boolean;
  mode?: string;
  suggestions?: string[];
  filters?: { env?: string | null; as_of?: string | null; as_known?: string | null };
}
interface Turn {
  id: number;
  q: string;
  time: Time;
  date: string;
  res?: Answer;
  err?: string;
}

const TODAY = new Date().toISOString().slice(0, 10);

const REPO_PROMPTS = [
  "What are the main modules and how do they connect?",
  "Where is the public API defined?",
  "Which files have tests, and what do they cover?",
  "What changed in the latest commit?",
];
const KNOWLEDGE_PROMPTS = [
  "What Python version does the production backend use?",
  "Which cache does production use?",
  "What runtime does the legacy worker use?",
  "What do we disagree about?",
];

function factCite(f: Fact): string | null {
  const ev = f.evidence?.[0];
  if (!ev) return f.sources?.[0] || null;
  return ev.source_location && /^L\d/.test(ev.source_location) ? `${ev.source_uri}:${ev.source_location}` : ev.source_uri;
}

function AnswerCard({ turn }: { turn: Turn }) {
  const [showFacts, setShowFacts] = useState(false);
  if (turn.err) return <ErrorBox error={turn.err} />;
  if (!turn.res) {
    return (
      <div className="msg-a" aria-busy="true">
        <div className="body">
          <Loading rows={3} />
        </div>
      </div>
    );
  }
  const r = turn.res;
  const refusal = r.insufficient_evidence;
  const chunks = r.chunks || [];
  return (
    <div className={refusal ? "msg-a refusal" : "msg-a"}>
      <div className="body">
        {refusal ? (
          <p style={{ marginBottom: 8 }}>
            <span className="tag tag-amber">Not enough evidence</span>
          </p>
        ) : null}
        <Markdown text={r.answer} />
        {refusal && r.suggestions?.length ? (
          <p className="t-small t-muted" style={{ marginTop: 10 }}>
            Things it does know about: {r.suggestions.slice(0, 5).join("; ")}.
          </p>
        ) : null}
      </div>
      {chunks.length ? (
        <div className="evidence-item">
          <div className="field-label" style={{ marginBottom: 6 }}>Code it read</div>
          <div className="row" style={{ gap: "6px 12px" }}>
            {chunks.slice(0, 8).map((c) => (
              <SourceRef key={c.chunk_id} src={`${c.file_path}:L${c.start_line}-L${c.end_line}`} label={`${c.file_path.split("/").pop()}:${c.start_line}–${c.end_line}${c.symbol_name ? ` · ${c.symbol_name}` : ""}`} />
            ))}
          </div>
        </div>
      ) : null}
      {r.facts.length ? (
        <div className="evidence-item">
          <button className="btn btn-sm btn-quiet" style={{ padding: 0, height: "auto" }} onClick={() => setShowFacts((s) => !s)} aria-expanded={showFacts}>
            <Icon.ChevronRight style={{ transform: showFacts ? "rotate(90deg)" : "none", transition: "transform 160ms var(--ease)" }} />
            {r.facts.length} facts behind this answer
          </button>
          {showFacts ? (
            <div style={{ marginTop: 10 }}>
              {r.facts.slice(0, 12).map((f) => (
                <FactRow key={f.fact_id} fact={f} right={<Link to={`/app/memory?fact=${f.fact_id}`} className="btn btn-sm btn-quiet">Trace</Link>} />
              ))}
            </div>
          ) : (
            <div className="row" style={{ gap: "6px 12px", marginTop: 6 }}>
              {Array.from(new Set(r.facts.map(factCite).filter(Boolean) as string[]))
                .slice(0, 6)
                .map((c) => (
                  <SourceRef key={c} src={c} />
                ))}
            </div>
          )}
        </div>
      ) : null}
      <div className="foot">
        <span>
          {r.kind === "repository" ? (r.used_llm ? `Written by ${r.provider}, from cited code only` : "Assembled from cited code and facts. No model used.") : r.mode || "Current belief"}
        </span>
        {turn.time !== "now" ? (
          <span className={turn.time === "as_of" ? "time-valid" : "time-recorded"}>
            {turn.time === "as_of" ? "True on" : "Known on"} {fmtDate(turn.date)}
          </span>
        ) : null}
        {r.filters?.env ? <span>{r.filters.env}</span> : null}
        {r.fallback_reason ? <span title={r.fallback_reason}>Model unavailable, used the local answer</span> : null}
      </div>
    </div>
  );
}

function AskMode() {
  const { projectId, project, health } = useWorkspace();
  const isRepo = project?.kind === "repository";
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [time, setTime] = useState<Time>("now");
  const [date, setDate] = useState(TODAY);
  const [useAi, setUseAi] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  const seq = useRef(0);

  useEffect(() => setTurns([]), [projectId]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [turns.length]);

  const send = async (question: string) => {
    const text = question.trim();
    if (!text) return;
    const id = ++seq.current;
    const turn: Turn = { id, q: text, time, date };
    setTurns((t) => [...t, turn]);
    setQ("");
    try {
      const res = await post<Answer>("/ask", {
        project: projectId,
        question: text,
        as_of: time === "as_of" ? date : undefined,
        as_known: time === "as_known" ? date : undefined,
        use_ai: useAi,
      });
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, res } : x)));
    } catch (e) {
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, err: (e as Error).message } : x)));
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void send(q);
  };
  const prompts = isRepo ? REPO_PROMPTS : KNOWLEDGE_PROMPTS;
  const busy = turns.some((t) => !t.res && !t.err);

  return (
    <div className="ask-shell">
      <div className="stack" style={{ gap: 0, minHeight: "52vh" }}>
        <div className="thread" aria-live="polite">
          {turns.length ? (
            turns.map((t) => (
              <div key={t.id} className="stack" style={{ gap: 12 }}>
                <div className="msg-q">{t.q}</div>
                <AnswerCard turn={t} />
              </div>
            ))
          ) : (
            <div className="empty" style={{ textAlign: "left", padding: "28px 0" }}>
              <h3>Ask about {isRepo ? "this codebase" : project?.name || "this workspace"}</h3>
              <p>Every answer cites the {isRepo ? "files and lines" : "sources"} it came from. If the evidence isn't there, it says so instead of guessing.</p>
              <div className="suggest" style={{ maxWidth: 520, marginTop: 14 }}>
                {prompts.map((p) => (
                  <button key={p} onClick={() => send(p)}>
                    {p}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div ref={end} />
        </div>
        <form className="composer" onSubmit={submit}>
          <div className="composer-box">
            <textarea
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void send(q);
                }
              }}
              rows={2}
              placeholder={isRepo ? "How does signing work? What calls TimestampSigner?" : "What does production use for caching?"}
              aria-label="Your question"
            />
            <div className="row-between">
              <span className="t-small t-muted">Enter to send · Shift+Enter for a new line</span>
              <button className="btn btn-primary btn-sm" type="submit" disabled={!q.trim() || busy}>
                <Icon.Send /> Ask
              </button>
            </div>
          </div>
        </form>
      </div>
      <aside className="ask-aside stack" style={{ gap: 14 }}>
        <Panel title="Point in time">
          <div className="stack" style={{ gap: 10 }}>
            <Seg<Time>
              label="Point in time"
              value={time}
              onChange={setTime}
              items={[
                { id: "now", label: "Now" },
                { id: "as_of", label: "True on" },
                { id: "as_known", label: "Known on" },
              ]}
            />
            {time !== "now" ? <input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Date" /> : null}
            <p className="t-small t-muted">
              {time === "as_of" ? (
                <>
                  <span className="time-valid">True on</span> answers with what was true in the world on that date.
                </>
              ) : time === "as_known" ? (
                <>
                  <span className="time-recorded">Known on</span> answers with only what MemoryMesh had recorded by then.
                </>
              ) : (
                "Answers use current facts."
              )}
            </p>
          </div>
        </Panel>
        {isRepo ? (
          <Panel title="Answer writer">
            <label className="check" title={health?.gemini ? "" : "Set GEMINI_API_KEY to enable"}>
              <input type="checkbox" checked={useAi && !!health?.gemini} disabled={!health?.gemini} onChange={(e) => setUseAi(e.target.checked)} /> Let Gemini write the answer
            </label>
            <p className="t-small t-muted" style={{ marginTop: 8 }}>
              {health?.gemini ? "It only sees the cited code and facts, and must cite them." : "Not configured. Answers are assembled locally from cited code and facts."}
            </p>
          </Panel>
        ) : null}
        {turns.length ? (
          <button className="btn btn-sm btn-quiet" onClick={() => setTurns([])} style={{ alignSelf: "flex-start" }}>
            Clear the conversation
          </button>
        ) : null}
      </aside>
    </div>
  );
}

interface ImpactItem {
  hop: number;
  entity_id?: string;
  label: string;
  entity_type: string;
  relation: string;
  target?: string;
  statement?: string;
  citations: string[];
}
interface ImpactRes {
  target: string;
  seeds: { entity_id: string; label: string; entity_type: string }[];
  dependents: ImpactItem[];
  tests: ImpactItem[];
  configs: ImpactItem[];
}

function ImpactList({ items, empty }: { items: ImpactItem[]; empty: string }) {
  if (!items.length) return <p className="t-small t-muted" style={{ padding: "12px 18px" }}>{empty}</p>;
  return (
    <div className="table-scroll">
      <table className="table">
        <thead>
          <tr>
            <th className="num">Step</th>
            <th>What</th>
            <th>How</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {items.map((d, i) => (
            <tr key={i}>
              <td className="num">{d.hop}</td>
              <td style={{ minWidth: 200 }}>
                <div className="mono" style={{ fontSize: 12.5, overflowWrap: "anywhere" }}>{d.label}</div>
                <div className="t-small t-muted">{d.entity_type}</div>
              </td>
              <td className="t-small">
                {d.relation.replace(/_/g, " ")} {d.target ? <span className="mono t-muted">{d.target.split("::").pop()}</span> : null}
              </td>
              <td>
                <div className="row" style={{ gap: 6 }}>
                  {d.citations.slice(0, 2).map((c) => (
                    <SourceRef key={c} src={c} />
                  ))}
                  {!d.citations.length ? <span className="t-muted">—</span> : null}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ImpactMode() {
  const { projectId } = useWorkspace();
  const [target, setTarget] = useQueryParam("target");
  const [draft, setDraft] = useState(target);
  const [depth, setDepth] = useState(3);
  const res = useAsync(() => post<ImpactRes>("/impact", { project: projectId, target, depth }), [projectId, target, depth], !!target);
  const d = res.data;
  return (
    <div className="stack">
      <form
        className="row"
        style={{ alignItems: "flex-end" }}
        onSubmit={(e) => {
          e.preventDefault();
          setTarget(draft.trim());
        }}
      >
        <div className="field" style={{ flex: "1 1 320px" }}>
          <label htmlFor="imp">If this changes…</label>
          <input id="imp" className="input mono" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="A file, class or function, e.g. Signer or src/auth/session.py" />
        </div>
        <div className="field" style={{ width: 150 }}>
          <label htmlFor="imp-d">Follow links</label>
          <select id="imp-d" className="select" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n} {n === 1 ? "step" : "steps"}
              </option>
            ))}
          </select>
        </div>
        <button className="btn btn-primary" type="submit" disabled={!draft.trim()}>
          Trace the impact
        </button>
      </form>
      {!target ? (
        <Empty title="See what a change would touch">MemoryMesh follows calls, imports and inheritance backwards from what you name, then lists the tests and config that cover it. Every line links to its source.</Empty>
      ) : res.loading ? (
        <Loading />
      ) : res.error ? (
        <ErrorBox error={res.error} onRetry={res.reload} />
      ) : d && !d.seeds.length ? (
        <Empty title={`Nothing called “${target}” is in memory`}>Check the spelling, or search the Explorer for the exact name.</Empty>
      ) : d ? (
        <>
          <div className="row t-small">
            <span className="t-muted">Matched</span>
            {d.seeds.slice(0, 6).map((s) => (
              <Link key={s.entity_id} to={`/app/graph?focus=${encodeURIComponent(s.entity_id)}`} className="tag">
                {s.label.split("::").pop()} · {s.entity_type}
              </Link>
            ))}
          </div>
          <Panel title={`${d.dependents.length} things depend on it`} sub="Step 1 uses it directly; later steps use something that does" tight>
            <ImpactList items={d.dependents} empty="Nothing in memory depends on it." />
          </Panel>
          <div className="grid-2-even">
            <Panel title={`Tests · ${d.tests.length}`} tight>
              <ImpactList items={d.tests} empty="No tests are linked to it. That's worth knowing before you change it." />
            </Panel>
            <Panel title={`Config · ${d.configs.length}`} tight>
              <ImpactList items={d.configs} empty="No config files reference it." />
            </Panel>
          </div>
        </>
      ) : null}
    </div>
  );
}

interface CompareRes {
  snapshot_a: Snapshot | null;
  snapshot_b: Snapshot | null;
  modified_files: string[];
  added: Fact[];
  expired: Fact[];
  added_total?: number;
  expired_total?: number;
}

function CompareMode() {
  const { projectId } = useWorkspace();
  const snaps = useAsync(() => get<{ snapshots: Snapshot[] }>("/snapshots", { project: projectId }), [projectId]);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [mod, setMod] = useState("");
  const [run, setRun] = useState(0);
  const list = snaps.data?.snapshots || [];
  const res = useAsync(() => post<CompareRes>("/compare", { project: projectId, a: a || undefined, b: b || undefined, module: mod || undefined }), [projectId, run], run > 0);
  const d = res.data;
  if (snaps.loading) return <Loading />;
  if (snaps.error) return <ErrorBox error={snaps.error} onRetry={snaps.reload} />;
  if (list.length < 1) return <Empty title="No snapshots yet">Map the repository first.</Empty>;
  const label = (s: Snapshot) => `${short(s.commit_sha, 7)} · ${(s.commit_message || "").slice(0, 48)} · ${fmtDate(s.recorded_at)}`;
  return (
    <div className="stack">
      {list.length < 2 ? (
        <div className="alert alert-info">
          Only one snapshot so far. Map the repository again at another commit (Add to memory, pick a commit) to compare two versions. You can still see what the latest snapshot added.
        </div>
      ) : null}
      <form
        className="form-grid"
        style={{ ["--cols" as string]: 4, alignItems: "end" }}
        onSubmit={(e) => {
          e.preventDefault();
          setRun((n) => n + 1);
        }}
      >
        <div className="field">
          <label htmlFor="cmp-a">From</label>
          <select id="cmp-a" className="select" value={a} onChange={(e) => setA(e.target.value)}>
            <option value="">The snapshot before</option>
            {list.map((s) => (
              <option key={s.snapshot_id} value={s.commit_sha}>{label(s)}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="cmp-b">To</label>
          <select id="cmp-b" className="select" value={b} onChange={(e) => setB(e.target.value)}>
            <option value="">The latest snapshot</option>
            {list.map((s) => (
              <option key={s.snapshot_id} value={s.commit_sha}>{label(s)}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="cmp-m">Only mentioning</label>
          <input id="cmp-m" className="input mono" value={mod} onChange={(e) => setMod(e.target.value)} placeholder="e.g. serializer" />
        </div>
        <div>
          <button className="btn btn-primary" type="submit">Compare</button>
        </div>
      </form>
      {!run ? (
        <Empty title="Compare two versions">See which facts appeared, which expired and which files changed between two mapped commits.</Empty>
      ) : res.loading ? (
        <Loading />
      ) : res.error ? (
        <ErrorBox error={res.error} onRetry={res.reload} />
      ) : d ? (
        <>
          <div className="snap-cols">
            {[d.snapshot_a, d.snapshot_b].map((s, i) => (
              <div className="inset" key={i}>
                <div className="field-label">{i ? "To" : "From"}</div>
                {s ? (
                  <>
                    <div className="mono" style={{ marginTop: 4 }}>{short(s.commit_sha, 12)}</div>
                    <div className="t-small t-soft">{s.commit_message}</div>
                    <div className="t-small t-muted time-recorded">Mapped {fmtTs(s.recorded_at)}</div>
                  </>
                ) : (
                  <div className="t-small t-muted" style={{ marginTop: 4 }}>No earlier snapshot.</div>
                )}
              </div>
            ))}
          </div>
          <Panel title={`Files changed · ${d.modified_files.length}`}>
            {d.modified_files.length ? (
              <div className="row" style={{ gap: "6px 12px" }}>
                {d.modified_files.map((f) => (
                  <SourceRef key={f} src={f} />
                ))}
              </div>
            ) : (
              <p className="t-small t-muted">No file-level changes recorded for the target commit.</p>
            )}
          </Panel>
          <div className="grid-2-even">
            <Panel title={`Added · ${d.added_total ?? d.added.length}`} sub="Recorded at or after the target snapshot" tight>
              {d.added.length ? d.added.slice(0, 40).map((f) => <FactRow key={f.fact_id} fact={f} />) : <p className="t-small t-muted" style={{ padding: 18 }}>Nothing new.</p>}
            </Panel>
            <Panel title={`No longer true · ${d.expired_total ?? d.expired.length}`} sub="Expired or replaced since the earlier snapshot" tight>
              {d.expired.length ? d.expired.slice(0, 40).map((f) => <FactRow key={f.fact_id} fact={f} />) : <p className="t-small t-muted" style={{ padding: 18 }}>Nothing expired.</p>}
            </Panel>
          </div>
        </>
      ) : null}
    </div>
  );
}

export function AskPage() {
  const { project } = useWorkspace();
  const isRepo = project?.kind === "repository";
  const [modeP, setMode] = useQueryParam("mode", "ask");
  const mode = (isRepo && ["impact", "compare"].includes(modeP) ? modeP : "ask") as Mode;
  return (
    <>
      <PageHead title="Ask" intro={isRepo ? "Ask about architecture, trace what a change would touch, or compare two commits. Answers cite file and line." : "Ask about what your team knows. Answers cite their sources and respect time."} />
      {isRepo ? (
        <Tabs<Mode>
          label="Ask modes"
          value={mode}
          onChange={(v) => setMode(v === "ask" ? "" : v)}
          items={[
            { id: "ask", label: "Question" },
            { id: "impact", label: "Change impact" },
            { id: "compare", label: "Compare commits" },
          ]}
        />
      ) : null}
      {mode === "impact" ? <ImpactMode /> : mode === "compare" ? <CompareMode /> : <AskMode />}
    </>
  );
}
