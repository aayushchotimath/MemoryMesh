import { useMemo, useRef, useState, type FormEvent } from "react";
import { get, post, type Fact, type GraphData } from "../api";
import { GraphCanvas, type GraphHandle } from "../GraphCanvas";
import { Icon } from "../icons";
import { ago, fmtDate, fmtNum, useAsync } from "../lib";
import { Link, useRouter } from "../router";
import { StatusMark } from "../ui";
import { useWorkspace } from "../workspace";

type DemoMode = "today" | "asof" | "asknown";

const DEMO_MODES: { id: DemoMode; label: string; params: Record<string, string> }[] = [
  { id: "today", label: "Today", params: { mode: "current" } },
  { id: "asof", label: "True on 5 Oct", params: { mode: "as_of", date: "2026-10-05" } },
  { id: "asknown", label: "Known on 22 Oct", params: { mode: "as_known", date: "2026-10-22" } },
];

const DEMO_NOTE: Record<DemoMode, string> = {
  today: "What MemoryMesh believes now. The dashed amber link is a claim two sources disagree on.",
  asof: "What was true in the world on 5 Oct. The backend still ran Python 3.10 then.",
  asknown: "What MemoryMesh knew on 22 Oct. The Valkey switch happened that day but wasn't recorded until the 23rd, so the cache still reads Redis.",
};

function SiteNav() {
  return (
    <header className="site-nav">
      <div className="inner">
        <Link to="/" className="brand" aria-label="MemoryMesh home">
          <Icon.Logo className="brand-mark" />
          MemoryMesh
        </Link>
        <nav aria-label="Sections">
          <a href="#why">Why it's different</a>
          <a href="#how">How it works</a>
          <a href="#features">What you get</a>
          <a href="#repositories">Repositories</a>
        </nav>
        <div className="right">
          <Link to="/app" className="btn btn-quiet">
            Open the app
          </Link>
          <Link to="/app/ingest" className="btn btn-primary">
            Map a repository
          </Link>
        </div>
      </div>
    </header>
  );
}

function ConnectForm() {
  const { navigate } = useRouter();
  const [value, setValue] = useState("");
  const [err, setErr] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const v = value.trim();
    if (!v) {
      setErr("Paste a GitHub link, owner/repo, or a local folder path.");
      return;
    }
    navigate(`/app/ingest?source=${encodeURIComponent(v)}`);
  };
  return (
    <form onSubmit={submit} data-enter="3">
      <div className="connect">
        <label htmlFor="hero-repo" className="sr-only" style={{ position: "absolute", left: -9999 }}>
          GitHub repository
        </label>
        <input
          id="hero-repo"
          className="input"
          placeholder="github.com/owner/repository"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setErr("");
          }}
          aria-invalid={!!err}
          aria-describedby="hero-repo-note"
          autoComplete="off"
          spellCheck={false}
        />
        <button className="btn btn-primary btn-lg" type="submit">
          Map this repository <Icon.Arrow className="arrow" />
        </button>
      </div>
      <p className="connect-note" id="hero-repo-note" role={err ? "alert" : undefined} style={err ? { color: "var(--red)" } : undefined}>
        {err || "Public repositories need no account or token. Everything runs on your machine."}
      </p>
    </form>
  );
}

function LiveDemo() {
  const { projects, setProjectId, refresh, toast } = useWorkspace();
  const atlas = projects.find((p) => p.project_id === "atlas");
  const [mode, setMode] = useState<DemoMode>("today");
  const [selected, setSelected] = useState<string | null>(null);
  const [seeding, setSeeding] = useState(false);
  const g = useRef<GraphHandle>(null);
  const params = DEMO_MODES.find((m) => m.id === mode)!.params;
  const hasAtlas = !!atlas && atlas.stats.facts_total > 0;
  const graph = useAsync(() => get<GraphData>("/graph", { project: "atlas", status: "current", max_nodes: 60, ...params }), [mode, hasAtlas], hasAtlas);

  const nodes = graph.data?.nodes || [];
  const sel = useMemo(() => {
    const id = selected || nodes.find((n) => n.data.label === "backend")?.data.id || nodes[0]?.data.id;
    return nodes.find((n) => n.data.id === id) || null;
  }, [selected, nodes]);

  const seed = async () => {
    setSeeding(true);
    try {
      await post("/demo/seed", { project: "atlas" });
      await refresh();
      toast("Atlas demo loaded.");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setSeeding(false);
    }
  };

  return (
    <div className="hero-frame" data-enter="4">
      <div className="frame-bar">
        <Icon.Logo size={20} />
        <span className="crumb">
          <b>Atlas</b> · Knowledge graph
        </span>
        <div className="ctrl" role="group" aria-label="Point in time">
          {DEMO_MODES.map((m) => (
            <button key={m.id} aria-pressed={mode === m.id} onClick={() => setMode(m.id)} disabled={!hasAtlas}>
              {m.label}
            </button>
          ))}
        </div>
      </div>
      <div className="frame-body">
        <div className="graph-stage">
          {hasAtlas && graph.data ? (
            <>
              <GraphCanvas
                ref={g}
                nodes={graph.data.nodes}
                edges={graph.data.edges}
                selected={sel?.data.id}
                onSelect={(s) => s?.kind === "node" && setSelected(s.id)}
                ariaLabel="Atlas knowledge graph. Use the panel beside it for the same facts as text."
              />
              <div className="graph-legend">
                <span className="legend-line">
                  <i /> current
                </span>
                <span className="legend-line">
                  <i className="contested" /> contested
                </span>
              </div>
            </>
          ) : (
            <div style={{ display: "grid", placeItems: "center", height: "100%", padding: 24, textAlign: "center" }}>
              {graph.loading ? (
                <span className="spinner" aria-label="Loading graph" />
              ) : (
                <div>
                  <p className="t-h2" style={{ marginBottom: 8 }}>
                    The Atlas demo isn't loaded yet
                  </p>
                  <p className="t-muted" style={{ marginBottom: 16, maxWidth: "44ch" }}>
                    Atlas is a small, fictional team history: a runtime upgrade, a cache switch and one argument about it.
                  </p>
                  <button className="btn btn-primary" onClick={seed} disabled={seeding}>
                    {seeding ? <span className="spinner" /> : null} Load the Atlas demo
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
        <aside className="frame-side" aria-label="Selected entity">
          {sel ? (
            <div>
              <div style={{ padding: "16px 18px", borderBottom: "1px solid var(--line)" }}>
                <div className="t-label t-muted">{sel.data.type}</div>
                <div className="t-h2" style={{ marginTop: 2 }}>
                  {sel.data.label}
                </div>
                <p className="t-small t-soft" style={{ marginTop: 8 }}>
                  {DEMO_NOTE[mode]}
                </p>
              </div>
              <ul className="list-plain" style={{ padding: "0 18px" }}>
                {(sel.data.facts as any[] | undefined)?.length ? (
                  (sel.data.facts as any[]).map((f) => (
                    <li key={f.fact_id} style={{ padding: "12px 0" }}>
                      <div>
                        <span className="t-muted">{f.relation}</span> <b>{f.object_label === sel.data.label ? f.subject_label : f.object_label}</b>
                      </div>
                      <div className="fact-meta" style={{ marginTop: 4 }}>
                        <StatusMark status={f.status} />
                        <span className="time-valid">from {fmtDate(f.valid_from)}</span>
                        <span className="time-recorded">recorded {fmtDate(f.recorded_at)}</span>
                      </div>
                      <div className="mono t-muted" style={{ fontSize: 11.5, marginTop: 4, overflowWrap: "anywhere" }}>
                        {(f.sources || [])[0]}
                      </div>
                    </li>
                  ))
                ) : (
                  <li className="t-muted">Click a node to see its facts.</li>
                )}
              </ul>
              <div style={{ padding: "12px 18px 18px" }}>
                <Link
                  to="/app/graph"
                  className="btn btn-sm btn-secondary"
                  onClick={() => setProjectId("atlas")}
                >
                  Open the full graph <Icon.Arrow className="arrow" />
                </Link>
              </div>
            </div>
          ) : (
            <div style={{ padding: 18 }} className="t-muted t-small">
              Facts for the selected node appear here.
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

function WhySection() {
  const { projects } = useWorkspace();
  const hasAtlas = projects.some((p) => p.project_id === "atlas" && p.stats.facts_total > 0);
  const all = useAsync(() => get<{ facts: Fact[] }>("/facts", { project: "atlas", view: "all" }), [hasAtlas], hasAtlas);
  const runtimeFacts = (all.data?.facts || []).filter((f) => f.subject_label === "backend" && f.predicate === "uses_runtime");
  const answer = runtimeFacts.find((f) => f.status !== "superseded" && f.authority >= 0.8);
  const rival = runtimeFacts.find((f) => f.status === "contested" && f.fact_id !== answer?.fact_id);
  return (
    <section className="section" id="why">
      <div className="wrap">
        <div className="eyebrow">Why it's different</div>
        <h2>Search finds every mention of a thing, but not which one is still true.</h2>
        <p className="t-lead">
          Code search shows every line that mentions a thing. It can't tell you what calls it, what changed last month, or which of two documents to believe. MemoryMesh keeps that context.
        </p>
        <div className="compare" style={{ marginTop: 40 }}>
          <div>
            <div className="head">Code search</div>
            <div className="q">"python" runtime production</div>
            {runtimeFacts.length ? (
              runtimeFacts.map((f) => (
                <div className="grep-line" key={f.fact_id} title={f.evidence?.[0]?.excerpt || ""}>
                  {f.sources[0]}: …uses <b>{f.object_label}</b>…
                </div>
              ))
            ) : (
              <>
                <div className="grep-line">docs/adr/ADR-001-backend-runtime.md: …uses <b>Python 3.10</b>…</div>
                <div className="grep-line">docs/adr/ADR-012-python-312-migration.md: …to <b>Python 3.12</b>…</div>
                <div className="grep-line">slack://atlas-eng/threads/runtime: …still <b>Python 3.10</b>…</div>
              </>
            )}
            <p className="t-small t-muted" style={{ marginTop: 14 }}>
              {runtimeFacts.length || 3} matches. Two of them say 3.10. You're left to work out which is current.
            </p>
          </div>
          <div>
            <div className="head">MemoryMesh</div>
            <div className="q">What runtime does production use?</div>
            {answer ? (
              <div>
                <p style={{ fontSize: 17, lineHeight: "26px" }}>
                  <b>{answer.object_label}</b>, true since {fmtDate(answer.valid_from)} and recorded on {fmtDate(answer.recorded_at)}.
                </p>
                <div className="fact-meta" style={{ marginTop: 8 }}>
                  <span className="mono">{answer.sources[0]}</span>
                </div>
                {rival ? (
                  <div className="alert alert-warn" style={{ marginTop: 14, fontSize: 13.5 }}>
                    <Icon.Conflict style={{ marginTop: 3, flex: "none" }} />
                    <span>
                      A {rival.sources[0]?.startsWith("slack") ? "Slack thread" : "second source"} from {fmtDate(rival.valid_from)} says {rival.object_label}. Both claims are kept and flagged for a person to decide.
                    </span>
                  </div>
                ) : null}
                <p className="t-small t-muted" style={{ marginTop: 14 }}>
                  The older 3.10 fact isn't deleted. It's history, with the date it stopped being true.
                </p>
              </div>
            ) : (
              <p className="t-soft">
                Python 3.12, true since 12 Oct and recorded on 13 Oct, from ADR-012. A Slack thread disagrees; both claims stay visible until someone decides.
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

const STEPS = [
  { n: "01", h: "Connect", p: "Paste a GitHub link or a local path. Pick a branch, or a single commit.", tech: "shallow clone · .gitignore · size limits" },
  { n: "02", h: "Map", p: "MemoryMesh reads the code and docs and finds modules, classes, functions and how they connect.", tech: "Python · JS/TS · Go · Java · Markdown · configs" },
  { n: "03", h: "Remember", p: "Each link becomes a fact with its source file, its commit, and two dates: when it became true and when we learned it.", tech: "SQLite · hash-chained ledger" },
  { n: "04", h: "Ask", p: "Ask in plain English. You get an answer with file and line references, or a straight “not enough evidence”.", tech: "full-text + vector + graph retrieval" },
];

function HowSection() {
  return (
    <section className="section alt" id="how">
      <div className="wrap">
        <div className="eyebrow">How it works</div>
        <h2>From a link to answers you can check, in four steps.</h2>
        <p className="t-lead">Most repositories map in a minute or two. Map the same repository again later and only the changed files are read.</p>
        <div className="pipeline">
          {STEPS.map((s) => (
            <div className="pipe" key={s.n}>
              <div className="n">{s.n}</div>
              <h3>{s.h}</h3>
              <p>{s.p}</p>
              <div className="tech">{s.tech}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function MiniHub() {
  const pts = [
    [60, 36, "auth"],
    [190, 30, "routing"],
    [216, 112, "sessions"],
    [44, 126, "models"],
  ] as const;
  return (
    <svg viewBox="0 0 260 160" width="100%" height="150" role="img" aria-label="A module linked to four others">
      {pts.map(([x, y], i) => (
        <line key={i} x1="130" y1="80" x2={x} y2={y} stroke="#9DB6E6" strokeWidth="1.5" />
      ))}
      <line x1="216" y1="112" x2="190" y2="30" stroke="#B54708" strokeWidth="1.5" strokeDasharray="4 3" />
      <circle cx="130" cy="80" r="15" fill="#0A0A0A" />
      <text x="130" y="112" textAnchor="middle" fontSize="11" fill="#0A0A0A" fontWeight="700">
        api
      </text>
      {pts.map(([x, y, l], i) => (
        <g key={l}>
          <circle cx={x} cy={y} r={i % 2 ? 9 : 11} fill={i % 2 ? "#fff" : "#1364E2"} stroke="#1364E2" strokeWidth="2" />
          <text x={x} y={y + 24} textAnchor="middle" fontSize="10.5" fill="#3D3D3D">
            {l}
          </text>
        </g>
      ))}
    </svg>
  );
}

function MiniAxes() {
  return (
    <div style={{ display: "grid", gap: 14, fontSize: 13 }}>
      <div>
        <div className="row-between t-small">
          <span className="time-valid" style={{ fontWeight: 700 }}>True in the world</span>
          <span className="t-muted">12 Oct</span>
        </div>
        <div style={{ position: "relative", height: 8, background: "var(--paper-3)", marginTop: 6 }}>
          <span style={{ position: "absolute", left: 0, width: "38%", top: 0, bottom: 0, background: "#B5B5B5" }} />
          <span style={{ position: "absolute", left: "38%", right: 0, top: 0, bottom: 0, background: "var(--blue)" }} />
        </div>
        <div className="row-between t-small t-muted" style={{ marginTop: 4 }}>
          <span>Python 3.10</span>
          <span>Python 3.12</span>
        </div>
      </div>
      <div>
        <div className="row-between t-small">
          <span className="time-recorded" style={{ fontWeight: 700 }}>Known to MemoryMesh</span>
          <span className="t-muted">13 Oct</span>
        </div>
        <div style={{ position: "relative", height: 8, background: "var(--paper-3)", marginTop: 6 }}>
          <span style={{ position: "absolute", left: 0, width: "44%", top: 0, bottom: 0, background: "#B5B5B5" }} />
          <span style={{ position: "absolute", left: "44%", right: 0, top: 0, bottom: 0, background: "var(--violet)" }} />
        </div>
      </div>
    </div>
  );
}

function MiniConflict() {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
      {[
        { v: "Python 3.12", s: "ADR-012 · reviewed", sc: 0.86, pick: true },
        { v: "Python 3.10", s: "Slack thread · untrusted", sc: 0.56, pick: false },
      ].map((c) => (
        <div key={c.v} style={{ background: "var(--paper)", border: `1px solid ${c.pick ? "var(--blue)" : "var(--line)"}`, borderRadius: 6, padding: 12 }}>
          <div style={{ fontSize: 17, fontWeight: 700 }}>{c.v}</div>
          <div className="t-small t-muted" style={{ margin: "4px 0 10px" }}>
            {c.s}
          </div>
          <div style={{ height: 6, background: "var(--paper-3)" }}>
            <div style={{ height: "100%", width: `${c.sc * 100}%`, background: c.pick ? "var(--blue)" : "var(--ink-3)" }} />
          </div>
          <div className="t-small" style={{ marginTop: 6 }}>
            score {c.sc.toFixed(2)} {c.pick ? "· suggested" : ""}
          </div>
        </div>
      ))}
    </div>
  );
}

function MiniCite() {
  return (
    <div className="inset" style={{ background: "var(--paper)", border: "1px solid var(--line)" }}>
      <p style={{ fontSize: 14.5 }}>
        <b>TimestampSigner.unsign</b> checks the signature, then rejects values older than <code>max_age</code>.
      </p>
      <div className="row" style={{ marginTop: 10, gap: 6 }}>
        <span className="srcref">src/itsdangerous/timed.py:L57–L62</span>
        <span className="srcref">src/itsdangerous/timed.py:L22–L167</span>
      </div>
    </div>
  );
}

function FeaturesSection() {
  return (
    <section className="section" id="features">
      <div className="wrap">
        <div className="eyebrow">What you get</div>
        <h2>Four things a wiki or a search box can't give you.</h2>
        <div className="features">
          <article className="feature">
            <div className="txt">
              <h3>See how the code fits together</h3>
              <p>Explore modules, classes and calls as a graph. Open any node to read the exact files and lines behind it, or trace what breaks if it changes.</p>
            </div>
            <div className="vis">
              <MiniHub />
            </div>
          </article>
          <article className="feature">
            <div className="txt">
              <h3>Know what was true, and when</h3>
              <p>Every fact has two dates: when it became true, and when MemoryMesh learned it. Rewind to any day and see the codebase, or the team's understanding of it, as it was.</p>
            </div>
            <div className="vis">
              <MiniAxes />
            </div>
          </article>
          <article className="feature">
            <div className="txt">
              <h3>Every answer shows its source</h3>
              <p>Answers cite file paths and line ranges you can open in one click. If the evidence isn't there, MemoryMesh says so instead of guessing.</p>
            </div>
            <div className="vis">
              <MiniCite />
            </div>
          </article>
          <article className="feature">
            <div className="txt">
              <h3>Disagreements stay in the open</h3>
              <p>When two sources conflict, both are kept. MemoryMesh scores them on authority, recency and corroboration, explains its suggestion, and waits for a person to decide.</p>
            </div>
            <div className="vis">
              <MiniConflict />
            </div>
          </article>
        </div>
      </div>
    </section>
  );
}

function ReposSection() {
  const { projects, setProjectId } = useWorkspace();
  const { navigate } = useRouter();
  const repos = projects.filter((p) => p.kind === "repository").slice(0, 6);
  const atlas = projects.find((p) => p.project_id === "atlas");
  const open = (id: string) => {
    setProjectId(id);
    navigate("/app");
  };
  return (
    <section className="section alt" id="repositories">
      <div className="wrap">
        <div className="row-between" style={{ alignItems: "flex-end" }}>
          <div>
            <div className="eyebrow">On this machine</div>
            <h2>Pick up where you left off.</h2>
          </div>
          <Link to="/app/ingest" className="btn btn-secondary">
            Map another repository
          </Link>
        </div>
        <div className="repo-list">
          {repos.map((p) => (
            <a
              key={p.project_id}
              href="/app"
              className="repo-card"
              onClick={(e) => {
                e.preventDefault();
                open(p.project_id);
              }}
            >
              <div className="row" style={{ gap: 8 }}>
                <Icon.Github />
                <span className="nm">{p.repo?.metadata?.full_name || p.project_id.replace(/^repo:/, "")}</span>
              </div>
              <p className="ds">{p.repo?.metadata?.description || "Local repository"}</p>
              <div className="mt">
                <span>{fmtNum(p.repo?.latest_snapshot?.files_processed)} files</span>
                <span>{fmtNum(p.stats.facts_current)} facts</span>
                <span>mapped {ago(p.repo?.updated_at)}</span>
              </div>
            </a>
          ))}
          {atlas ? (
            <a
              href="/app"
              className="repo-card"
              onClick={(e) => {
                e.preventDefault();
                open("atlas");
              }}
            >
              <div className="row" style={{ gap: 8 }}>
                <Icon.Layers />
                <span className="nm">Atlas demo</span>
              </div>
              <p className="ds">A fictional team's decisions: a runtime upgrade, a cache switch, and one open disagreement.</p>
              <div className="mt">
                <span>{atlas.stats.facts_current} current facts</span>
                <span>{atlas.stats.facts_historical} in history</span>
                <span>{atlas.stats.conflicts_open} open conflict{atlas.stats.conflicts_open === 1 ? "" : "s"}</span>
              </div>
            </a>
          ) : null}
          {!repos.length && !atlas ? (
            <div className="repo-card" style={{ gridColumn: "1 / -1" }}>
              <p className="nm">Nothing mapped yet</p>
              <p className="ds">Paste a GitHub link at the top of the page to map your first repository.</p>
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export function Home() {
  const { health } = useWorkspace();
  return (
    <div className="site">
      <a className="skip-link" href="#top">
        Skip to content
      </a>
      <SiteNav />
      <main id="top">
        <section className="hero">
          <div className="wrap">
            <h1 className="t-display" data-enter="1">
              Understand any <span className="hl-blue">codebase</span>. Remember <span className="hl-violet">why</span> it works.
            </h1>
            <p className="t-lead" data-enter="2">
              MemoryMesh turns a repository into a living knowledge graph: code, architecture, decisions and changes, each tied to the date it became true and the file that proves it.
            </p>
            <ConnectForm />
            <LiveDemo />
          </div>
        </section>
        <WhySection />
        <HowSection />
        <FeaturesSection />
        <ReposSection />
        <section className="cta">
          <div className="wrap">
            <h2>Start with one repository.</h2>
            <p>It runs on your machine and needs no account.</p>
            <div className="row">
              <Link to="/app/ingest" className="btn btn-primary btn-lg">
                Map a repository <Icon.Arrow className="arrow" />
              </Link>
              <Link to="/app" className="btn btn-secondary btn-lg">
                Open the app
              </Link>
            </div>
          </div>
        </section>
      </main>
      <footer className="site-foot">
        <div className="wrap">
          <span>MemoryMesh {health ? `v${health.version}` : ""} · Apache-2.0 · Local-first engineering memory</span>
          <span>Graph rendering by Cytoscape.js (MIT). Graphify-compatible graph.json.</span>
        </div>
      </footer>
    </div>
  );
}
