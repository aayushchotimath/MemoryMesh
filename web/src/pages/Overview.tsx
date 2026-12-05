import { useState } from "react";
import { get, post, type Fact, type Job, type Overview } from "../api";
import { Icon } from "../icons";
import { fmtNum, fmtTs, langColor, short, useAsync } from "../lib";
import { Link, useRouter } from "../router";
import { Empty, ErrorBox, FactRow, Loading, OutcomeLine, PageHead, Panel, Stats } from "../ui";
import { useWorkspace } from "../workspace";

interface FilesResp {
  languages: { language: string; files: number; bytes: number; symbols: number }[];
  key_modules: { entity_id: string; label: string; entity_type: string; inbound: number }[];
}

function RunningJobs() {
  const jobs = useAsync(() => get<{ jobs: Job[] }>("/jobs"), []);
  const running = (jobs.data?.jobs || []).filter((j) => j.status === "running");
  if (!running.length) return null;
  return (
    <div className="alert alert-info" style={{ marginBottom: 20 }}>
      <span className="spinner" style={{ marginTop: 4 }} />
      <div style={{ flex: 1 }}>
        Mapping <b>{running[0].slug}</b>: {running[0].message} ({Math.round(running[0].progress * 100)}%)
      </div>
      <Link to={`/app/ingest?job=${running[0].job_id}`} className="btn btn-sm btn-secondary">
        View progress
      </Link>
    </div>
  );
}

function RepoOverview({ data }: { data: Overview }) {
  const { projectId } = useWorkspace();
  const repo = data.repo!;
  const snap = repo.latest_snapshot;
  const files = useAsync(() => get<FilesResp>("/repo/files", { project: projectId }), [projectId]);
  const langs = files.data?.languages || [];
  const totalFiles = langs.reduce((a, l) => a + l.files, 0) || 1;
  const name = repo.metadata?.full_name || data.project.replace(/^repo:/, "");
  return (
    <>
      <PageHead
        title={name}
        intro={repo.metadata?.description || (repo.source_kind === "local" ? repo.local_path : "Mapped from GitHub")}
        actions={
          <>
            <Link to="/app/ask" className="btn btn-primary">
              Ask about this code
            </Link>
            <Link to={`/app/ingest?source=${encodeURIComponent(repo.source_url || repo.local_path || "")}`} className="btn btn-secondary">
              Map a newer commit
            </Link>
          </>
        }
      />
      <RunningJobs />
      <Stats
        items={[
          { v: fmtNum(snap?.files_processed), k: "Files read", d: `${fmtNum(snap?.files_discovered)} found, ${fmtNum(snap?.files_skipped)} skipped` },
          { v: fmtNum(snap?.symbols_extracted), k: "Symbols", d: "classes, functions, methods" },
          { v: fmtNum(data.stats.facts_current), k: "Current facts", d: `${fmtNum(data.stats.facts_historical)} kept as history` },
          { v: fmtNum(data.repo?.snapshot_count), k: "Snapshots", d: snap ? `latest ${short(snap.commit_sha, 7)}` : "none yet" },
        ]}
      />
      <div className="grid-2" style={{ marginTop: 20 }}>
        <div className="stack">
          <Panel title="Languages" sub={`${fmtNum(totalFiles)} files in the latest snapshot`} action={<Link to="/app/explore" className="btn btn-sm btn-quiet">Browse files</Link>}>
            {files.loading ? (
              <Loading rows={2} />
            ) : files.error ? (
              <ErrorBox error={files.error} onRetry={files.reload} />
            ) : (
              <>
                <div className="langbar" aria-hidden="true">
                  {langs.map((l, i) => (
                    <span key={l.language} style={{ width: `${(l.files / totalFiles) * 100}%`, background: langColor(l.language, i) }} />
                  ))}
                </div>
                <table className="table" style={{ marginTop: 14 }}>
                  <thead>
                    <tr>
                      <th>Language</th>
                      <th className="num">Files</th>
                      <th className="num">Symbols</th>
                      <th className="num">Share</th>
                    </tr>
                  </thead>
                  <tbody>
                    {langs.slice(0, 8).map((l, i) => (
                      <tr key={l.language}>
                        <td>
                          <span className="row" style={{ gap: 8 }}>
                            <span style={{ width: 9, height: 9, background: langColor(l.language, i), display: "inline-block" }} />
                            {l.language}
                          </span>
                        </td>
                        <td className="num">{fmtNum(l.files)}</td>
                        <td className="num">{fmtNum(l.symbols)}</td>
                        <td className="num">{Math.round((l.files / totalFiles) * 100)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </Panel>
          <Panel title="Most depended-on" sub="Modules and classes with the most incoming links" tight>
            {files.data?.key_modules?.length ? (
              <table className="table">
                <tbody>
                  {files.data.key_modules.slice(0, 8).map((m) => (
                    <tr key={m.entity_id}>
                      <td className="mono" style={{ overflowWrap: "anywhere" }}>
                        {m.label}
                      </td>
                      <td>
                        <span className="tag">{m.entity_type}</span>
                      </td>
                      <td className="num">{m.inbound} links</td>
                      <td style={{ width: 1 }}>
                        <Link to={`/app/graph?focus=${encodeURIComponent(m.entity_id)}`} className="btn btn-sm btn-quiet">
                          Graph
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <Empty title="No hubs found">This snapshot has no modules with incoming links yet.</Empty>
            )}
          </Panel>
        </div>
        <div className="stack">
          <Panel title="Latest snapshot">
            {snap ? (
              <dl className="kv">
                <dt>Commit</dt>
                <dd className="mono">{short(snap.commit_sha, 12)}</dd>
                <dt>Message</dt>
                <dd>{snap.commit_message || "—"}</dd>
                <dt>Branch</dt>
                <dd>{snap.branch || "—"}</dd>
                <dt>Author</dt>
                <dd>{snap.commit_author || "—"}</dd>
                <dt>Committed</dt>
                <dd className="time-valid">{fmtTs(snap.commit_date)}</dd>
                <dt>Mapped</dt>
                <dd className="time-recorded">{fmtTs(snap.recorded_at)}</dd>
                <dt>Took</dt>
                <dd>
                  {snap.duration_sec}s · {snap.peak_mem_mb} MB peak
                </dd>
                <dt>Status</dt>
                <dd>
                  {snap.status === "partial" ? (
                    <span className="mark mark-contested">Partial — file limit reached</span>
                  ) : snap.status === "completed" ? (
                    <span className="mark mark-ok">Complete</span>
                  ) : (
                    snap.status
                  )}
                </dd>
                <dt>Ledger</dt>
                <dd>{data.chain_verified ? <span className="mark mark-ok">Verified</span> : <span className="mark mark-rejected">Broken at #{data.chain_bad_seq}</span>}</dd>
              </dl>
            ) : (
              <Empty title="No snapshot yet" />
            )}
          </Panel>
          <Panel title="Next steps">
            <div className="suggest">
              <Link to="/app/ask" className="btn btn-secondary" style={{ justifyContent: "space-between" }}>
                Ask how the code is organised <Icon.Arrow className="arrow" />
              </Link>
              <Link to="/app/graph" className="btn btn-secondary" style={{ justifyContent: "space-between" }}>
                Explore the dependency graph <Icon.Arrow className="arrow" />
              </Link>
              <Link to="/app/ask?mode=impact" className="btn btn-secondary" style={{ justifyContent: "space-between" }}>
                Trace what a change would affect <Icon.Arrow className="arrow" />
              </Link>
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}

function groupBySubject(facts: Fact[]): [string, Fact[]][] {
  const m = new Map<string, Fact[]>();
  for (const f of facts) {
    const list = m.get(f.subject_label) || [];
    list.push(f);
    m.set(f.subject_label, list);
  }
  return [...m.entries()];
}

function DemoControls() {
  const { projectId, refresh, toast } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const run = async (reset: boolean) => {
    setBusy(true);
    try {
      const res = await post<{ summary: any }>("/demo/seed", { project: projectId, reset });
      await refresh();
      const dup = res.summary?.duplicates;
      toast(reset ? "Database reset and Atlas reloaded." : dup && !Object.keys(res.summary?.written_counts || {}).length ? `Atlas is already loaded. ${dup} duplicates skipped, nothing written.` : "Atlas demo loaded.");
      setConfirmReset(false);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Demo data" sub="The Atlas scenario: six claims and one rejected rumour">
      <div className="stack" style={{ gap: 12 }}>
        <button className="btn btn-secondary" onClick={() => run(false)} disabled={busy}>
          Load Atlas again
        </button>
        <p className="t-small t-muted">Loading it twice changes nothing. Duplicates are skipped without touching the ledger.</p>
        <div className="divider" />
        {confirmReset ? (
          <div className="alert alert-warn">
            <div style={{ flex: 1 }}>
              This deletes every workspace in the current database file, including mapped repositories, then reloads Atlas.
              <div className="row" style={{ marginTop: 10 }}>
                <button className="btn btn-sm btn-danger" onClick={() => run(true)} disabled={busy}>
                  Delete and reload
                </button>
                <button className="btn btn-sm btn-quiet" onClick={() => setConfirmReset(false)}>
                  Cancel
                </button>
              </div>
            </div>
          </div>
        ) : (
          <button className="btn btn-quiet" onClick={() => setConfirmReset(true)} disabled={busy} style={{ color: "var(--red)" }}>
            Reset the database
          </button>
        )}
      </div>
    </Panel>
  );
}

function KnowledgeOverview({ data }: { data: Overview }) {
  const { project } = useWorkspace();
  const { navigate } = useRouter();
  const s = data.stats;
  const groups = groupBySubject(data.current_facts);
  return (
    <>
      <PageHead
        title={project?.name || data.project}
        intro="What this team currently believes, what changed, and where sources disagree. Every line below is backed by a recorded source."
        actions={
          <>
            <Link to="/app/ask" className="btn btn-primary">
              Ask a question
            </Link>
            <Link to="/app/ingest" className="btn btn-secondary">
              Add a claim
            </Link>
          </>
        }
      />
      <RunningJobs />
      {data.open_conflicts.length ? (
        <div className="alert alert-warn" style={{ marginBottom: 20 }}>
          <Icon.Conflict style={{ marginTop: 3, flex: "none" }} />
          <div style={{ flex: 1 }}>
            <b>
              {data.open_conflicts.length} open conflict{data.open_conflicts.length > 1 ? "s" : ""}.
            </b>{" "}
            {data.open_conflicts[0].subject_label} {data.open_conflicts[0].predicate_label}: {data.open_conflicts[0].members.join(" or ")}. Both claims are kept until someone decides.
          </div>
          <Link to="/app/conflicts" className="btn btn-sm btn-secondary">
            Review
          </Link>
        </div>
      ) : null}
      <Stats
        items={[
          { v: s.facts_current, k: "Current facts", d: `${s.facts_contested} contested` },
          { v: s.facts_historical, k: "In history", d: "superseded, never deleted" },
          { v: s.evidence, k: "Sources", d: `across ${s.entities} entities` },
          { v: s.events, k: "Ledger events", d: data.chain_verified ? "hash chain verified" : `broken at #${data.chain_bad_seq}` },
        ]}
      />
      <div className="grid-2" style={{ marginTop: 20 }}>
        <Panel title="Current facts" sub="Grouped by subject" tight action={<Link to="/app/memory" className="btn btn-sm btn-quiet">See history</Link>}>
          {groups.length ? (
            groups.map(([subject, list]) => (
              <div key={subject}>
                <div className="t-label t-muted" style={{ padding: "14px 18px 0" }}>
                  {subject}
                </div>
                {list.map((f) => (
                  <FactRow key={f.fact_id} fact={f} onOpen={(x) => navigate(`/app/memory?fact=${x.fact_id}`)} />
                ))}
              </div>
            ))
          ) : (
            <Empty title="Nothing recorded yet" action={<Link to="/app/ingest" className="btn btn-primary">Add your first claim</Link>}>
              Add a claim with a source, extract claims from notes, or load the Atlas demo.
            </Empty>
          )}
        </Panel>
        <div className="stack">
          <Panel title="Recent activity" tight>
            {data.recent_ingestions.length ? (
              <ul className="list-plain" style={{ padding: "0 18px" }}>
                {data.recent_ingestions.slice(0, 7).map((r, i) => (
                  <li key={r.ingest_id || i} style={{ padding: "12px 0" }}>
                    <OutcomeLine outcome={r.outcome} reason={r.reason} />
                    <div className="t-small t-muted time-recorded" style={{ marginTop: 4 }}>
                      {fmtTs(r.recorded_at)}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty title="No activity yet" />
            )}
          </Panel>
          {data.project === "atlas" ? <DemoControls /> : null}
        </div>
      </div>
    </>
  );
}

export function OverviewPage() {
  const { projectId, projects, project } = useWorkspace();
  const ov = useAsync(() => get<Overview>("/overview", { project: projectId }), [projectId, project?.stats.events], !!projectId);
  if (!projects.length) {
    return (
      <>
        <PageHead title="Welcome to MemoryMesh" intro="Map a repository to start, or load the Atlas demo to see how temporal memory works." />
        <Panel>
          <Empty title="No workspaces yet" action={<Link to="/app/ingest" className="btn btn-primary">Map a repository</Link>}>
            A workspace is one mapped repository or one team's knowledge base.
          </Empty>
          <div style={{ maxWidth: 420, margin: "0 auto" }}>
            <DemoControls />
          </div>
        </Panel>
      </>
    );
  }
  if (ov.loading && !ov.data) return <Panel><Loading rows={6} /></Panel>;
  if (ov.error) return <ErrorBox error={ov.error} onRetry={ov.reload} />;
  if (!ov.data) return null;
  return ov.data.kind === "repository" ? <RepoOverview data={ov.data} /> : <KnowledgeOverview data={ov.data} />;
}
