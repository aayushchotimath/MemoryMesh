import { useEffect, useRef, useState, type FormEvent } from "react";
import { get, post, type Ingestion, type Job } from "../api";
import { Icon } from "../icons";
import { fmtDate, fmtNum, fmtTs, OUTCOME_COPY, short, useAsync } from "../lib";
import { Link, useQueryParam } from "../router";
import { Empty, ErrorBox, Loading, OutcomeLine, PageHead, Panel, Stats, Tabs } from "../ui";
import { useWorkspace } from "../workspace";

type TabId = "repo" | "claim" | "text" | "graphify" | "log";

interface Meta {
  source_kind: "github" | "local";
  slug: string;
  project_id: string;
  metadata: { full_name: string; default_branch: string | null; branches: string[]; description?: string | null; stars?: number | null; language?: string | null; private?: boolean; warning?: string };
  commits: { sha: string; message: string; author: string; date: string }[];
  commit_note: string | null;
  already_ingested: boolean;
  latest_snapshot: { commit_sha: string; recorded_at: string } | null;
}

const STAGES: { id: string; label: string; match: string[] }[] = [
  { id: "connect", label: "Connect", match: ["queued", "metadata", "clone", "checkout"] },
  { id: "scan", label: "Scan the file tree", match: ["preprocess"] },
  { id: "parse", label: "Read code and docs", match: ["parse"] },
  { id: "record", label: "Record facts and sources", match: ["graph"] },
  { id: "index", label: "Build the search index", match: ["index"] },
  { id: "done", label: "Done", match: ["done"] },
];

function stageIndex(stage: string): number {
  return Math.max(0, STAGES.findIndex((s) => s.match.includes(stage)));
}

function JobProgress({ jobId, onDone }: { jobId: string; onDone: (j: Job) => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const doneCb = useRef(onDone);
  doneCb.current = onDone;
  useEffect(() => {
    // Poll until the job ends; onDone fires once per job, even if the parent re-renders.
    let stopped = false;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const j = await get<Job>(`/jobs/${jobId}`);
        if (stopped) return;
        setJob(j);
        if (j.status !== "running") {
          stopped = true;
          doneCb.current(j);
          return;
        }
      } catch (e) {
        if (!stopped) setErr((e as Error).message);
        return;
      }
      timer = window.setTimeout(tick, 700);
    };
    void tick();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [jobId]);
  if (err) return <ErrorBox error={err} />;
  if (!job) return <Loading rows={3} />;
  const cur = stageIndex(job.stage);
  const msgFor = (i: number) => {
    const s = STAGES[i];
    const last = [...job.log].reverse().find((l) => s.match.includes(l.stage));
    return last?.message;
  };
  return (
    <div>
      <div className="row-between" style={{ marginBottom: 10 }}>
        <div className="t-h3">
          {job.status === "running" ? "Mapping" : job.status === "completed" ? "Mapped" : "Couldn't map"} {job.slug}
        </div>
        <span className="t-small t-muted">
          {Math.round(job.progress * 100)}% · {job.elapsed_sec}s
        </span>
      </div>
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(job.progress * 100)} aria-label="Mapping progress">
        <span style={{ transform: `scaleX(${job.progress})` }} />
      </div>
      <ol className="stages" style={{ marginTop: 14 }}>
        {STAGES.map((s, i) => {
          const state = job.status === "failed" && i === cur ? "failed" : job.status === "completed" || i < cur ? "done" : i === cur ? "active" : "pending";
          return (
            <li key={s.id} className={`stage ${state}`}>
              <span className="dot" aria-hidden="true" />
              <div>
                <div className="name">{s.label}</div>
                {state !== "pending" && msgFor(i) ? <div className="msg">{msgFor(i)}</div> : null}
              </div>
              <span className="t-small t-muted">{state === "done" ? "done" : state === "active" ? "working" : state === "failed" ? "failed" : ""}</span>
            </li>
          );
        })}
      </ol>
      {job.status === "failed" ? (
        <div style={{ marginTop: 12 }}>
          <ErrorBox error={`${job.error}. Check the link and branch, or try a smaller file limit.`} />
        </div>
      ) : null}
    </div>
  );
}

function Summary({ job }: { job: Job }) {
  const { setProjectId } = useWorkspace();
  const r = job.result!;
  const langs = Object.entries((r.languages || {}) as Record<string, number>).sort((a, b) => b[1] - a[1]);
  const skipped = Object.entries((r.skipped_reasons || {}) as Record<string, number>).sort((a, b) => b[1] - a[1]);
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="alert alert-ok">
        <Icon.Check style={{ marginTop: 3, flex: "none" }} />
        <div style={{ flex: 1 }}>
          <b>{r.repo}</b> is mapped at commit <span className="mono">{short(r.commit_sha, 10)}</span> on {r.branch}.
          {r.status === "partial" ? " The file limit was reached, so this is a partial map. Raise the limit or narrow the paths to cover more." : ""}
        </div>
      </div>
      <Stats
        items={[
          { v: fmtNum(r.files_processed), k: "Files read", d: `${fmtNum(r.unchanged_files_skipped)} unchanged, skipped` },
          { v: fmtNum(r.symbols_extracted), k: "Symbols", d: `${r.parse_errors} parse errors` },
          { v: fmtNum(r.relationships_extracted), k: "Links", d: `${fmtNum(r.facts_written)} new facts` },
          { v: `${r.provenance_coverage_pct}%`, k: "With a source", d: r.chain_verified ? "ledger verified" : "ledger check failed" },
        ]}
      />
      <div className="grid-2-even">
        <div>
          <div className="field-label" style={{ marginBottom: 8 }}>
            Languages
          </div>
          <div className="chips">
            {langs.map(([l, n]) => (
              <span className="tag" key={l}>
                {l} · {n}
              </span>
            ))}
          </div>
        </div>
        <div>
          <div className="field-label" style={{ marginBottom: 8 }}>
            Skipped files
          </div>
          {skipped.length ? (
            <div className="chips">
              {skipped.map(([k, n]) => (
                <span className="tag" key={k}>
                  {k.replace(/_/g, " ")} · {n}
                </span>
              ))}
            </div>
          ) : (
            <span className="t-small t-muted">None</span>
          )}
        </div>
      </div>
      {r.parse_error_samples?.length ? (
        <details>
          <summary className="t-small" style={{ cursor: "pointer" }}>
            {r.parse_errors} files couldn't be parsed
          </summary>
          <ul className="list-plain mono" style={{ fontSize: 12 }}>
            {r.parse_error_samples.map((e: any, i: number) => (
              <li key={i}>{typeof e === "string" ? e : JSON.stringify(e)}</li>
            ))}
          </ul>
        </details>
      ) : null}
      <div className="row">
        <Link to="/app" className="btn btn-primary" onClick={() => setProjectId(r.project_id)}>
          Open the overview
        </Link>
        <Link to="/app/ask" className="btn btn-secondary" onClick={() => setProjectId(r.project_id)}>
          Ask about it
        </Link>
        <Link to="/app/graph" className="btn btn-quiet" onClick={() => setProjectId(r.project_id)}>
          See the graph
        </Link>
      </div>
    </div>
  );
}

function RepoTab() {
  const { refresh, toast, health } = useWorkspace();
  const [sourceParam] = useQueryParam("source");
  const [jobId, setJobId] = useQueryParam("job");
  const [source, setSource] = useState(sourceParam || "");
  const [token, setToken] = useState("");
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaErr, setMetaErr] = useState<string | null>(null);
  const [looking, setLooking] = useState(false);
  const [branch, setBranch] = useState("");
  const [commit, setCommit] = useState("");
  const [customSha, setCustomSha] = useState("");
  const [maxFiles, setMaxFiles] = useState(600);
  const [maxKb, setMaxKb] = useState(512);
  const [paths, setPaths] = useState("");
  const [tests, setTests] = useState(true);
  const [apiEmb, setApiEmb] = useState(false);
  const [starting, setStarting] = useState(false);
  const [startErr, setStartErr] = useState<string | null>(null);
  const [finished, setFinished] = useState<Job | null>(null);

  const lookup = async (src = source, br?: string) => {
    if (!src.trim()) {
      setMetaErr("Paste a GitHub link, owner/repo, or a local folder path.");
      return;
    }
    setLooking(true);
    setMetaErr(null);
    try {
      const m = await post<Meta>("/repo/metadata", { source: src.trim(), token: token || undefined, branch: br || undefined });
      setMeta(m);
      if (!br) setBranch(m.metadata.default_branch || "");
      setCommit("");
    } catch (e) {
      setMeta(null);
      setMetaErr((e as Error).message);
    } finally {
      setLooking(false);
    }
  };

  useEffect(() => {
    if (sourceParam && !jobId) void lookup(sourceParam);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const start = async (e: FormEvent) => {
    e.preventDefault();
    if (!source.trim()) {
      setStartErr("Paste a GitHub link, owner/repo, or a local folder path.");
      return;
    }
    setStarting(true);
    setStartErr(null);
    setFinished(null);
    try {
      const sha = commit === "__custom" ? customSha.trim() : commit;
      const res = await post<{ job_id: string }>("/repo/ingest", {
        source: source.trim(),
        token: token || undefined,
        branch: branch || undefined,
        commit_sha: sha || undefined,
        max_files: maxFiles,
        max_kb: maxKb,
        include_paths: paths,
        include_tests: tests,
        use_api_embeddings: apiEmb,
      });
      setJobId(res.job_id);
    } catch (err) {
      setStartErr((err as Error).message);
    } finally {
      setStarting(false);
    }
  };

  const onDone = async (j: Job) => {
    setFinished(j);
    if (j.status === "completed") {
      await refresh();
      toast(`${j.slug} is mapped.`);
    }
  };

  return (
    <div className="grid-2">
      <form className="stack" onSubmit={start}>
        <Panel title="1. Choose a repository" sub="A GitHub link, owner/repo, or a folder on this machine">
          <div className="stack" style={{ gap: 14 }}>
            <div className="row" style={{ alignItems: "flex-end", flexWrap: "nowrap" }}>
              <div className="field" style={{ flex: 1 }}>
                <label htmlFor="src">Repository</label>
                <input
                  id="src"
                  className="input mono"
                  value={source}
                  onChange={(e) => setSource(e.target.value)}
                  placeholder="https://github.com/pallets/flask"
                  spellCheck={false}
                  autoComplete="off"
                />
              </div>
              <button type="button" className="btn btn-secondary" onClick={() => lookup()} disabled={looking}>
                {looking ? <span className="spinner" /> : null} Look it up
              </button>
            </div>
            <div className="field">
              <label htmlFor="tok">GitHub token (optional)</label>
              <input id="tok" type="password" className="input" value={token} onChange={(e) => setToken(e.target.value)} placeholder={health?.github_token ? "Using GITHUB_TOKEN from the environment" : "Only for private repositories"} autoComplete="off" />
              <span className="hint">Kept in memory for this request only and scrubbed from logs.</span>
            </div>
            {metaErr ? <ErrorBox error={metaErr} /> : null}
            {meta ? (
              <div className="inset">
                <div className="row-between">
                  <div className="row" style={{ gap: 8 }}>
                    {meta.source_kind === "github" ? <Icon.Github /> : <Icon.Folder />}
                    <b>{meta.metadata.full_name}</b>
                    {meta.metadata.private ? <span className="tag">private</span> : null}
                  </div>
                  <span className="t-small t-muted">
                    {meta.metadata.language || ""}
                    {meta.metadata.stars ? ` · ${fmtNum(meta.metadata.stars)} stars` : ""}
                  </span>
                </div>
                {meta.metadata.description ? <p className="t-small t-soft" style={{ marginTop: 6 }}>{meta.metadata.description}</p> : null}
                {meta.already_ingested && meta.latest_snapshot ? (
                  <p className="t-small" style={{ marginTop: 8, color: "var(--violet)" }}>
                    Already mapped at {short(meta.latest_snapshot.commit_sha, 7)} on {fmtDate(meta.latest_snapshot.recorded_at)}. Mapping again only reads files that changed.
                  </p>
                ) : null}
                {meta.metadata.warning ? <p className="t-small t-muted" style={{ marginTop: 6 }}>GitHub's API was unavailable, so branches came from git directly.</p> : null}
              </div>
            ) : null}
          </div>
        </Panel>

        <Panel title="2. Pick a version" sub="Leave as is to map the latest commit on the default branch">
          <div className="form-grid" style={{ ["--cols" as string]: 2 }}>
            <div className="field">
              <label htmlFor="br">Branch</label>
              {meta?.metadata.branches?.length ? (
                <select
                  id="br"
                  className="select"
                  value={branch}
                  onChange={(e) => {
                    setBranch(e.target.value);
                    void lookup(source, e.target.value);
                  }}
                >
                  {meta.metadata.branches.map((b) => (
                    <option key={b} value={b}>
                      {b}
                      {b === meta.metadata.default_branch ? " (default)" : ""}
                    </option>
                  ))}
                </select>
              ) : (
                <input id="br" className="input" value={branch} onChange={(e) => setBranch(e.target.value)} placeholder="default branch" />
              )}
            </div>
            <div className="field">
              <label htmlFor="cm">Commit</label>
              <select id="cm" className="select" value={commit} onChange={(e) => setCommit(e.target.value)}>
                <option value="">Latest on {branch || "the default branch"}</option>
                {(meta?.commits || []).map((c) => (
                  <option key={c.sha} value={c.sha}>
                    {c.sha.slice(0, 7)} · {c.message.slice(0, 56)}
                  </option>
                ))}
                <option value="__custom">Another commit (paste a SHA)</option>
              </select>
            </div>
            {commit === "__custom" ? (
              <div className="field span-all">
                <label htmlFor="sha">Commit SHA</label>
                <input id="sha" className="input mono" value={customSha} onChange={(e) => setCustomSha(e.target.value)} placeholder="e.g. 672971d" />
              </div>
            ) : null}
            {meta?.commit_note ? <p className="t-small t-muted span-all">{meta.commit_note}</p> : null}
          </div>
        </Panel>

        <Panel title="3. Set limits" sub="Big repositories map faster with a file cap or a few paths">
          <div className="form-grid" style={{ ["--cols" as string]: 2 }}>
            <div className="field">
              <label htmlFor="mf">Most files to read</label>
              <input id="mf" type="number" className="input" min={10} max={10000} step={10} value={maxFiles} onChange={(e) => setMaxFiles(Number(e.target.value))} />
            </div>
            <div className="field">
              <label htmlFor="mk">Largest file (KB)</label>
              <input id="mk" type="number" className="input" min={16} max={4096} step={16} value={maxKb} onChange={(e) => setMaxKb(Number(e.target.value))} />
            </div>
            <div className="field span-all">
              <label htmlFor="ip">Only these paths (optional)</label>
              <input id="ip" className="input mono" value={paths} onChange={(e) => setPaths(e.target.value)} placeholder="src/auth, src/api" />
              <span className="hint">Comma-separated folder prefixes.</span>
            </div>
            <label className="check">
              <input type="checkbox" checked={tests} onChange={(e) => setTests(e.target.checked)} /> Include tests
            </label>
            <label className="check" title={health?.gemini ? "" : "Set GEMINI_API_KEY to enable"}>
              <input type="checkbox" checked={apiEmb} onChange={(e) => setApiEmb(e.target.checked)} disabled={!health?.gemini} /> Use Gemini embeddings
            </label>
          </div>
        </Panel>
        {startErr ? <ErrorBox error={startErr} /> : null}
        <div>
          <button type="submit" className="btn btn-primary btn-lg" disabled={starting || (!!jobId && !finished)}>
            {starting ? <span className="spinner" /> : null} Map this repository
          </button>
        </div>
      </form>

      <div className="stack" style={{ position: "sticky", top: 84 }}>
        <Panel title="Progress">
          {jobId ? (
            <JobProgress jobId={jobId} onDone={onDone} />
          ) : (
            <div className="t-small t-soft">
              <p>Mapping runs in the background. You can leave this page; the overview shows the status.</p>
              <ol style={{ paddingLeft: 18, margin: "12px 0 0", lineHeight: "24px" }}>
                {STAGES.slice(0, 5).map((s) => (
                  <li key={s.id}>{s.label}</li>
                ))}
              </ol>
            </div>
          )}
        </Panel>
        {finished?.status === "completed" && finished.result ? (
          <Panel title="Summary">
            <Summary job={finished} />
          </Panel>
        ) : null}
      </div>
    </div>
  );
}

const TODAY = new Date().toISOString().slice(0, 10);

function ClaimTab() {
  const { projectId, refresh, toast } = useWorkspace();
  const preds = useAsync(() => get<{ predicates: { name: string; cardinality: string }[] }>("/predicates"), []);
  const [f, setF] = useState({
    subject: "backend",
    subject_type: "service",
    predicate: "uses_runtime",
    object: "Python 3.13",
    object_type: "technology",
    object_kind: "entity",
    env: "production",
    valid_from: TODAY,
    change: "auto",
    confidence: 0.85,
    authority: 0.7,
    statement: "",
    attach: true,
    source_uri: "",
    source_kind: "doc",
    source_location: "",
    trust_level: "reviewed",
    excerpt: "",
    source_date: "",
  });
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof typeof f, v: any) => setF((x) => ({ ...x, [k]: v }));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (f.attach && !f.source_uri.trim()) {
      setErr("Add a source, such as a file path, URL or ticket. Claims without one are rejected.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      const claim = {
        subject: f.subject,
        subject_type: f.subject_type,
        predicate: f.predicate,
        object: f.object,
        object_type: f.object_type,
        object_kind: f.object_kind,
        scope: f.env === "global" ? {} : { env: f.env },
        valid_from: f.valid_from,
        change: f.change,
        confidence: Number(f.confidence),
        authority: Number(f.authority),
        statement: f.statement || null,
        actor: "human:web",
        evidence: f.attach
          ? [
              {
                source_uri: f.source_uri,
                source_kind: f.source_kind,
                source_location: f.source_location || null,
                trust_level: f.trust_level,
                excerpt: f.excerpt || null,
                source_date: f.source_date || null,
              },
            ]
          : [],
      };
      const r = await post<any>("/claims", { project: projectId, claim });
      setResult(r);
      await refresh();
      toast(`${OUTCOME_COPY[r.outcome]?.word || r.outcome}. ${OUTCOME_COPY[r.outcome]?.line || ""}`.trim());
    } catch (e2) {
      setErr((e2 as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const types = ["service", "technology", "team", "concept", "code", "document", "decision"];
  return (
    <div className="grid-2">
      <form onSubmit={submit} className="stack">
        <Panel title="The claim" sub="Who or what, the relationship, and the value">
          <div className="form-grid">
            <div className="field">
              <label htmlFor="c-s">Subject</label>
              <input id="c-s" className="input" value={f.subject} onChange={(e) => set("subject", e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="c-p">Relationship</label>
              <select id="c-p" className="select" value={f.predicate} onChange={(e) => set("predicate", e.target.value)}>
                {(preds.data?.predicates || [{ name: f.predicate, cardinality: "" }]).map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.name.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-o">Value</label>
              <input id="c-o" className="input" value={f.object} onChange={(e) => set("object", e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="c-st">Subject type</label>
              <select id="c-st" className="select" value={f.subject_type} onChange={(e) => set("subject_type", e.target.value)}>
                {types.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-ok">Value is</label>
              <select id="c-ok" className="select" value={f.object_kind} onChange={(e) => set("object_kind", e.target.value)}>
                <option value="entity">a thing (linkable)</option>
                <option value="literal">plain text</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-ot">Value type</label>
              <select id="c-ot" className="select" value={f.object_type} onChange={(e) => set("object_type", e.target.value)}>
                {types.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-env">Environment</label>
              <select id="c-env" className="select" value={f.env} onChange={(e) => set("env", e.target.value)}>
                {["production", "staging", "development", "test", "global"].map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-vf" className="time-valid">True from</label>
              <input id="c-vf" type="date" className="input" value={f.valid_from} onChange={(e) => set("valid_from", e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="c-ch">If it overlaps a current fact</label>
              <select id="c-ch" className="select" value={f.change} onChange={(e) => set("change", e.target.value)}>
                <option value="auto">Decide for me</option>
                <option value="supersede">It replaces the old value</option>
                <option value="assert">Treat as a competing claim</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-cf">Confidence · {Number(f.confidence).toFixed(2)}</label>
              <input id="c-cf" type="range" min={0} max={1} step={0.05} value={f.confidence} onChange={(e) => set("confidence", e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="c-au">Source authority · {Number(f.authority).toFixed(2)}</label>
              <input id="c-au" type="range" min={0} max={1} step={0.05} value={f.authority} onChange={(e) => set("authority", e.target.value)} />
            </div>
            <div className="field span-all">
              <label htmlFor="c-stm">Statement (optional)</label>
              <input id="c-stm" className="input" value={f.statement} onChange={(e) => set("statement", e.target.value)} placeholder="Written for you from the fields above if left blank" />
            </div>
          </div>
        </Panel>
        <Panel
          title="The source"
          sub="Every fact needs one"
          action={
            <label className="check">
              <input type="checkbox" checked={f.attach} onChange={(e) => set("attach", e.target.checked)} /> Attach a source
            </label>
          }
        >
          {f.attach ? (
            <div className="form-grid">
              <div className="field span-2">
                <label htmlFor="c-su">Where it's written down</label>
                <input id="c-su" className="input mono" value={f.source_uri} onChange={(e) => set("source_uri", e.target.value)} placeholder="docs/adr/ADR-031.md or https://…" />
              </div>
              <div className="field">
                <label htmlFor="c-sk">Kind</label>
                <select id="c-sk" className="select" value={f.source_kind} onChange={(e) => set("source_kind", e.target.value)}>
                  {["doc", "code", "commit", "pull_request", "issue", "conversation", "human", "inference", "import", "other"].map((t) => (
                    <option key={t} value={t}>
                      {t.replace("_", " ")}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="c-sl">Section or lines</label>
                <input id="c-sl" className="input" value={f.source_location} onChange={(e) => set("source_location", e.target.value)} placeholder="Section 2" />
              </div>
              <div className="field">
                <label htmlFor="c-tr">Trust</label>
                <select id="c-tr" className="select" value={f.trust_level} onChange={(e) => set("trust_level", e.target.value)}>
                  <option value="trusted">trusted</option>
                  <option value="reviewed">reviewed</option>
                  <option value="untrusted">untrusted</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="c-sd">Source date (optional)</label>
                <input id="c-sd" type="date" className="input" value={f.source_date} onChange={(e) => set("source_date", e.target.value)} />
              </div>
              <div className="field span-all">
                <label htmlFor="c-ex">Quote (optional)</label>
                <textarea id="c-ex" className="textarea" rows={2} value={f.excerpt} onChange={(e) => set("excerpt", e.target.value)} placeholder="The sentence in the source that says this" />
              </div>
            </div>
          ) : (
            <div className="alert alert-warn">Without a source this claim will be rejected. That's on purpose: MemoryMesh doesn't record what it can't trace.</div>
          )}
        </Panel>
        {err ? <ErrorBox error={err} /> : null}
        <div>
          <button className="btn btn-primary btn-lg" type="submit" disabled={busy}>
            {busy ? <span className="spinner" /> : null} Record this claim
          </button>
        </div>
      </form>
      <div className="stack" style={{ position: "sticky", top: 84 }}>
        <Panel title="What happens next">
          {result ? (
            <div className="stack" style={{ gap: 12 }}>
              <OutcomeLine outcome={result.outcome} reason={result.reason} />
              {result.fact_id ? (
                <Link to={`/app/memory?fact=${result.fact_id}`} className="btn btn-sm btn-secondary" style={{ alignSelf: "flex-start" }}>
                  Trace this fact
                </Link>
              ) : null}
              {result.conflict_id ? (
                <Link to="/app/conflicts" className="btn btn-sm btn-secondary" style={{ alignSelf: "flex-start" }}>
                  Review the conflict
                </Link>
              ) : null}
            </div>
          ) : (
            <ul className="list-plain t-small t-soft">
              <li><b>Added</b> when nothing overlaps.</li>
              <li><b>Superseded</b> when it replaces an older value. The old one is kept as history.</li>
              <li><b>Coexists</b> when the subject or scope differs.</li>
              <li><b>Conflict</b> when two sources disagree. Both are kept for review.</li>
              <li><b>Rejected</b> when there's no source.</li>
              <li><b>Duplicate</b> when it's already recorded. Nothing changes.</li>
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

const EXAMPLE = `2026-10-01: Production backend uses Python 3.10. Source: docs/adr/ADR-001-backend-runtime.md
2026-10-12: Production backend migrated to Python 3.12. Source: docs/adr/ADR-012-python-312-migration.md
2026-10-15: Legacy worker uses Python 3.10. Source: docs/legacy-worker.md
2026-10-20: Production cache uses Redis. Source: docs/adr/ADR-020-cache.md
2026-10-22: Production cache migrated to Valkey. Source: docs/adr/ADR-022-valkey-migration.md`;

function TextTab() {
  const { projectId, health, refresh, toast } = useWorkspace();
  const [text, setText] = useState("");
  const [source, setSource] = useState("");
  const [useGemini, setUseGemini] = useState(false);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (record: boolean) => {
    setBusy(true);
    setErr(null);
    try {
      const r = await post<any>("/extract", { project: projectId, text, source_uri: source, use_gemini: useGemini, record });
      setRes(r);
      if (record) {
        await refresh();
        toast(`${r.results?.length || 0} claims processed.`);
      }
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="grid-2">
      <Panel title="Paste notes, ADRs or meeting minutes" sub="Lines with a date and a source work best" action={<button className="btn btn-sm btn-quiet" onClick={() => setText(EXAMPLE)}>Use the Atlas example</button>}>
        <div className="stack" style={{ gap: 14 }}>
          <textarea className="textarea mono" rows={10} value={text} onChange={(e) => setText(e.target.value)} aria-label="Text to extract claims from" placeholder="2026-11-02: Payments service uses PostgreSQL 16. Source: docs/adr/ADR-040.md" />
          <div className="form-grid" style={{ ["--cols" as string]: 2 }}>
            <div className="field">
              <label htmlFor="t-src">Fallback source</label>
              <input id="t-src" className="input mono" value={source} onChange={(e) => setSource(e.target.value)} placeholder="Used when a line names none" />
            </div>
            <label className="check" style={{ alignSelf: "end", height: 40 }} title={health?.gemini ? "" : "Set GEMINI_API_KEY to enable"}>
              <input type="checkbox" checked={useGemini} disabled={!health?.gemini} onChange={(e) => setUseGemini(e.target.checked)} /> Use Gemini {health?.gemini ? "" : "(not configured)"}
            </label>
          </div>
          {err ? <ErrorBox error={err} /> : null}
          <div className="row">
            <button className="btn btn-secondary" onClick={() => run(false)} disabled={busy || !text.trim()}>
              Preview claims
            </button>
            <button className="btn btn-primary" onClick={() => run(true)} disabled={busy || !text.trim()}>
              {busy ? <span className="spinner" /> : null} Extract and record
            </button>
          </div>
        </div>
      </Panel>
      <Panel title={res ? `${res.candidates.length} claims found` : "Claims"} sub={res ? `Read by ${res.provider === "gemini" ? "Gemini" : "local rules"}` : "Nothing is recorded until you choose"} tight>
        {res?.note ? <div className="alert alert-info" style={{ margin: 12 }}>{res.note}</div> : null}
        {res ? (
          res.candidates.length ? (
            <ul className="list-plain" style={{ padding: "0 18px" }}>
              {res.candidates.map((c: any, i: number) => (
                <li key={i} style={{ padding: "12px 0" }}>
                  <div>
                    <b>{c.subject}</b> <span className="t-muted">{c.predicate.replace(/_/g, " ")}</span> <b>{c.object}</b>
                  </div>
                  <div className="fact-meta" style={{ marginTop: 4 }}>
                    <span className="time-valid">from {fmtDate(c.valid_from)}</span>
                    <span className="mono">{c.evidence?.[0]?.source_uri || "no source"}</span>
                  </div>
                  {res.results?.[i] ? <div style={{ marginTop: 6 }}><OutcomeLine outcome={res.results[i].outcome} reason={res.results[i].reason} /></div> : null}
                </li>
              ))}
            </ul>
          ) : (
            <Empty title="No claims recognised">The local rules look for runtime, cache and database statements with a date. Try the Atlas example to see the format.</Empty>
          )
        ) : (
          <Empty title="Preview first">You'll see each claim and its source before anything is written.</Empty>
        )}
      </Panel>
    </div>
  );
}

function GraphifyTab() {
  const { projectId, refresh, toast } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [fileName, setFileName] = useState("");
  const send = async (body: Record<string, unknown>) => {
    setBusy(true);
    setErr(null);
    try {
      const r = await post<any>("/graphify/import", { project: projectId, ...body });
      setRes(r);
      await refresh();
      toast("Graph imported.");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setFileName(file.name);
    try {
      const data = JSON.parse(await file.text());
      await send({ data });
    } catch {
      setErr("That file isn't valid JSON.");
    }
  };
  return (
    <div className="grid-2">
      <Panel title="Import a Graphify graph.json" sub="Nodes become entities, links become facts. Code links stay multi-valued, so they never create false conflicts.">
        <div className="stack" style={{ gap: 14 }}>
          <label className="field">
            <span className="field-label">graph.json file</span>
            <input type="file" accept="application/json,.json" className="input" style={{ paddingTop: 8 }} onChange={(e) => onFile(e.target.files?.[0])} />
            {fileName ? <span className="hint">{fileName}</span> : null}
          </label>
          <div className="row">
            <button className="btn btn-secondary" onClick={() => send({ sample: true })} disabled={busy}>
              {busy ? <span className="spinner" /> : null} Import the bundled sample
            </button>
          </div>
          {err ? <ErrorBox error={err} /> : null}
        </div>
      </Panel>
      <Panel title="Result">
        {res ? (
          <div className="stack" style={{ gap: 10 }}>
            <p>
              {res.candidates ?? "—"} links read. {res.duplicates ? `${res.duplicates} already recorded.` : ""}
            </p>
            <div className="chips">
              {Object.entries(res.counts || {}).map(([k, v]) => (
                <span className="tag" key={k}>
                  {k} · {String(v)}
                </span>
              ))}
            </div>
          </div>
        ) : (
          <Empty title="Nothing imported yet" />
        )}
      </Panel>
    </div>
  );
}

function LogTab() {
  const { projectId } = useWorkspace();
  const st = useAsync(() => get<{ ingestions: Ingestion[] }>("/ingestions", { project: projectId, limit: 60 }), [projectId]);
  return (
    <Panel title="Recent claims" sub="Every outcome, including rejected and duplicate claims" tight>
      {st.loading ? (
        <Loading />
      ) : st.error ? (
        <div style={{ padding: 16 }}>
          <ErrorBox error={st.error} onRetry={st.reload} />
        </div>
      ) : st.data?.ingestions.length ? (
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Outcome</th>
                <th>Recorded</th>
                <th>Fact</th>
              </tr>
            </thead>
            <tbody>
              {st.data.ingestions.map((r, i) => (
                <tr key={r.ingest_id || i}>
                  <td style={{ minWidth: 320 }}>
                    <OutcomeLine outcome={r.outcome} reason={r.reason} />
                  </td>
                  <td className="time-recorded" style={{ whiteSpace: "nowrap" }}>
                    {fmtTs(r.recorded_at)}
                  </td>
                  <td>{r.fact_id ? <Link to={`/app/memory?fact=${r.fact_id}`} className="mono">{r.fact_id.slice(-10)}</Link> : <span className="t-muted">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title="No claims yet" />
      )}
    </Panel>
  );
}

export function IngestPage() {
  const { project } = useWorkspace();
  const [tabParam, setTab] = useQueryParam("tab", "repo");
  const tab = (["repo", "claim", "text", "graphify", "log"].includes(tabParam) ? tabParam : "repo") as TabId;
  return (
    <>
      <PageHead
        title="Add to memory"
        intro={
          tab === "repo"
            ? "Map a repository into facts you can search, graph and question. Nothing leaves this machine except the clone from GitHub."
            : `Add claims to ${project?.name || "this workspace"}. Each one is checked against what's already known before it's recorded.`
        }
      />
      <Tabs
        label="Ways to add"
        value={tab}
        onChange={(v) => setTab(v === "repo" ? "" : v)}
        items={[
          { id: "repo", label: "Map a repository" },
          { id: "claim", label: "Add a claim" },
          { id: "text", label: "Extract from text" },
          { id: "graphify", label: "Import Graphify" },
          { id: "log", label: "Recent claims" },
        ]}
      />
      {tab === "repo" ? <RepoTab /> : tab === "claim" ? <ClaimTab /> : tab === "text" ? <TextTab /> : tab === "graphify" ? <GraphifyTab /> : <LogTab />}
    </>
  );
}
