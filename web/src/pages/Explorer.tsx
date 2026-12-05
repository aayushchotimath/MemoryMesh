import { useMemo, useState, type ReactNode } from "react";
import { get } from "../api";
import { Icon } from "../icons";
import { fmtNum, langColor, useAsync, useDebounced } from "../lib";
import { Link, useQueryParam } from "../router";
import { Empty, ErrorBox, Loading, PageHead, Panel, SourceView } from "../ui";
import { useWorkspace } from "../workspace";

interface RepoFile {
  file_path: string;
  language: string | null;
  file_kind: string;
  size_bytes: number;
  symbol_count: number;
}
interface FilesResp {
  files: RepoFile[];
  languages: { language: string; files: number; bytes: number; symbols: number }[];
  key_modules: { entity_id: string; label: string; entity_type: string; inbound: number }[];
}
interface Hit {
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string | null;
  chunk_kind: string;
  snip: string;
}

interface Dir {
  name: string;
  path: string;
  dirs: Map<string, Dir>;
  files: RepoFile[];
  count: number;
}

function buildTree(files: RepoFile[]): Dir {
  const root: Dir = { name: "", path: "", dirs: new Map(), files: [], count: 0 };
  for (const f of files) {
    const parts = f.file_path.split("/");
    let cur = root;
    cur.count++;
    for (let i = 0; i < parts.length - 1; i++) {
      const p = parts.slice(0, i + 1).join("/");
      if (!cur.dirs.has(parts[i])) cur.dirs.set(parts[i], { name: parts[i], path: p, dirs: new Map(), files: [], count: 0 });
      cur = cur.dirs.get(parts[i])!;
      cur.count++;
    }
    cur.files.push(f);
  }
  return root;
}

function TreeDir({ dir, depth, open, toggle, current, onPick }: { dir: Dir; depth: number; open: Set<string>; toggle: (p: string) => void; current: string; onPick: (p: string) => void }) {
  const out: ReactNode[] = [];
  const dirs = [...dir.dirs.values()].sort((a, b) => a.name.localeCompare(b.name));
  for (const d of dirs) {
    const isOpen = open.has(d.path);
    out.push(
      <li key={`d:${d.path}`}>
        <button type="button" onClick={() => toggle(d.path)} aria-expanded={isOpen} style={{ paddingLeft: 8 + depth * 14 }}>
          <Icon.ChevronRight style={{ transform: isOpen ? "rotate(90deg)" : "none", transition: "transform 160ms var(--ease)", flex: "none" }} />
          <Icon.Folder style={{ flex: "none" }} />
          <span className="nm">{d.name}</span>
          <span className="ct">{d.count}</span>
        </button>
        {isOpen ? <TreeDir dir={d} depth={depth + 1} open={open} toggle={toggle} current={current} onPick={onPick} /> : null}
      </li>,
    );
  }
  for (const f of dir.files) {
    const name = f.file_path.split("/").pop()!;
    out.push(
      <li key={f.file_path}>
        <button type="button" aria-current={current === f.file_path} onClick={() => onPick(f.file_path)} style={{ paddingLeft: 8 + depth * 14 + 18 }} title={f.file_path}>
          <Icon.File style={{ flex: "none", color: langColor(f.language || "") }} />
          <span className="nm">{name}</span>
          {f.symbol_count ? <span className="ct">{f.symbol_count}</span> : null}
        </button>
      </li>,
    );
  }
  return <ul className="list-plain" style={{ padding: 0 }}>{out}</ul>;
}

function Snip({ text }: { text: string }) {
  const parts = text.split(/(\[\[|\]\])/);
  let on = false;
  const out: ReactNode[] = [];
  parts.forEach((p, i) => {
    if (p === "[[") on = true;
    else if (p === "]]") on = false;
    else if (p) out.push(on ? <b key={i}>{p}</b> : p);
  });
  return <div className="grep-line">{out}</div>;
}

export function ExplorerPage() {
  const { projectId, project } = useWorkspace();
  const [file, setFile] = useQueryParam("file");
  const [line, setLine] = useQueryParam("line");
  const [filter, setFilter] = useState("");
  const [query, setQuery] = useState("");
  const dq = useDebounced(query.trim(), 300);
  const files = useAsync(() => get<FilesResp>("/repo/files", { project: projectId }), [projectId], project?.kind === "repository");
  const hits = useAsync(() => get<{ results: Hit[] }>("/repo/search", { project: projectId, q: dq }), [projectId, dq], !!dq);
  const [open, setOpen] = useState<Set<string>>(new Set());

  const filtered = useMemo(() => {
    const all = files.data?.files || [];
    const f = filter.trim().toLowerCase();
    return f ? all.filter((x) => x.file_path.toLowerCase().includes(f)) : all;
  }, [files.data, filter]);
  const tree = useMemo(() => buildTree(filtered), [filtered]);
  // While filtering, open every folder so matches are visible.
  const openSet = useMemo(() => {
    if (!filter.trim()) return open;
    const s = new Set<string>();
    for (const f of filtered) {
      const parts = f.file_path.split("/");
      for (let i = 1; i < parts.length; i++) s.add(parts.slice(0, i).join("/"));
    }
    return s;
  }, [filter, filtered, open]);

  const toggle = (p: string) =>
    setOpen((s) => {
      const n = new Set(s);
      if (n.has(p)) n.delete(p);
      else n.add(p);
      return n;
    });
  const pick = (p: string, ln?: number) => {
    setFile(p);
    setLine(ln ? String(ln) : "");
    const parts = p.split("/");
    setOpen((s) => {
      const n = new Set(s);
      for (let i = 1; i < parts.length; i++) n.add(parts.slice(0, i).join("/"));
      return n;
    });
  };

  if (project?.kind !== "repository") {
    return (
      <>
        <PageHead title="Explorer" />
        <Empty title="The explorer is for repositories" action={<Link to="/app/ingest" className="btn btn-primary">Map a repository</Link>}>
          {project?.name || "This workspace"} holds team knowledge, not code. Map a repository to browse its files and source.
        </Empty>
      </>
    );
  }

  const d = files.data;
  const totalFiles = d?.languages.reduce((a, l) => a + l.files, 0) || 0;
  const selected = d?.files.find((f) => f.file_path === file);
  const startLine = line ? Number(line) : undefined;

  return (
    <>
      <PageHead
        title="Explorer"
        intro="Browse the files MemoryMesh read, search the indexed code, and open any line it cites."
        actions={
          selected ? (
            <Link to={`/app/graph?path=${encodeURIComponent(selected.file_path)}`} className="btn btn-secondary">
              <Icon.Graph /> Graph this file
            </Link>
          ) : null
        }
      />
      {files.error ? <ErrorBox error={files.error} onRetry={files.reload} /> : null}
      {d ? (
        <div className="stack" style={{ gap: 14, marginBottom: 20 }}>
          <div className="langbar" aria-hidden="true">
            {d.languages.map((l, i) => (
              <span key={l.language} style={{ width: `${(l.files / (totalFiles || 1)) * 100}%`, background: langColor(l.language, i) }} />
            ))}
          </div>
          <div className="row t-small" style={{ gap: "6px 16px" }}>
            {d.languages.slice(0, 8).map((l, i) => (
              <span key={l.language} className="row" style={{ gap: 6 }}>
                <span style={{ width: 8, height: 8, background: langColor(l.language, i), display: "inline-block" }} />
                <b>{l.language}</b> <span className="t-muted">{fmtNum(l.files)} files · {fmtNum(l.symbols)} symbols</span>
              </span>
            ))}
          </div>
        </div>
      ) : null}
      <div className="graph-layout explorer-layout">
        <aside className="graph-side">
          <div className="field">
            <label htmlFor="code-q">Search the code</label>
            <input id="code-q" className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="signature, timestamp, Signer…" />
          </div>
          {dq ? (
            <div>
              <h3>{hits.loading ? "Searching…" : `${hits.data?.results.length || 0} matches`}</h3>
              {hits.error ? <ErrorBox error={hits.error} /> : null}
              <ul className="list-plain">
                {(hits.data?.results || []).map((h, i) => (
                  <li key={i}>
                    <button type="button" className="neighbor" style={{ borderBottom: 0, flexDirection: "column", alignItems: "stretch", gap: 3, padding: 0 }} onClick={() => pick(h.file_path, h.start_line)}>
                      <span className="mono lbl" style={{ fontSize: 12 }}>
                        {h.file_path}:{h.start_line}
                      </span>
                      {h.symbol_name ? <span className="rel">{h.chunk_kind} {h.symbol_name}</span> : null}
                      <Snip text={h.snip || ""} />
                    </button>
                  </li>
                ))}
              </ul>
              {hits.data && !hits.data.results.length ? <p className="t-small t-muted">Nothing in the index matches. Try a symbol name.</p> : null}
            </div>
          ) : null}
          <div>
            <div className="row-between" style={{ marginBottom: 8 }}>
              <h3 style={{ margin: 0 }}>Files {d ? `· ${fmtNum(filtered.length)}` : ""}</h3>
            </div>
            <input className="input" style={{ height: 32, marginBottom: 8 }} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by path" aria-label="Filter files by path" />
            {files.loading ? <Loading rows={8} /> : <nav className="tree" aria-label="Files"><TreeDir dir={tree} depth={0} open={openSet} toggle={toggle} current={file} onPick={(p) => pick(p)} /></nav>}
          </div>
        </aside>
        <section style={{ minWidth: 0 }}>
          {file ? (
            <>
              <div className="row-between" style={{ padding: "12px 16px", borderBottom: "1px solid var(--line)" }}>
                <div className="mono" style={{ fontSize: 13, fontWeight: 700, overflowWrap: "anywhere" }}>{file}</div>
                <button className="btn btn-sm btn-quiet" onClick={() => { setFile(""); setLine(""); }}>
                  <Icon.Close /> Close
                </button>
              </div>
              <SourceView key={file} path={file} start={startLine} end={startLine} height="calc(100dvh - 220px)" />
            </>
          ) : (
            <div style={{ padding: 20 }}>
              <Panel title="Most depended-on" sub="Modules and classes other code links to most. Good places to start reading." tight>
                {d?.key_modules.length ? (
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Module</th>
                        <th>Type</th>
                        <th className="num">Inbound links</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {d.key_modules.map((m) => {
                        const asFile = d.files.find((f) => m.label === f.file_path || m.label.endsWith(f.file_path) || f.file_path.endsWith(m.label));
                        return (
                          <tr key={m.entity_id}>
                            <td className="mono" style={{ fontSize: 12.5, overflowWrap: "anywhere" }}>{m.label}</td>
                            <td>{m.entity_type}</td>
                            <td className="num">{fmtNum(m.inbound)}</td>
                            <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                              {asFile ? (
                                <button className="btn btn-sm btn-quiet" onClick={() => pick(asFile.file_path)}>Open</button>
                              ) : null}
                              <Link to={`/app/graph?focus=${encodeURIComponent(m.entity_id)}`} className="btn btn-sm btn-quiet">Graph</Link>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                ) : files.loading ? (
                  <Loading />
                ) : (
                  <Empty title="No links recorded yet" />
                )}
              </Panel>
              <p className="t-small t-muted" style={{ marginTop: 14 }}>Pick a file on the left, or search for a symbol.</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
