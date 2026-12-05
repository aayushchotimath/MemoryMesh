import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "./icons";
import { ago, fmtNum } from "./lib";
import { Link, useRouter } from "./router";
import { SourceDrawer, Toasts } from "./ui";
import { useWorkspace } from "./workspace";
import { Home } from "./pages/Home";
import { OverviewPage } from "./pages/Overview";
import { IngestPage } from "./pages/Ingest";
import { ExplorerPage } from "./pages/Explorer";
import { GraphPage } from "./pages/Graph";
import { AskPage } from "./pages/Ask";
import { MemoryPage } from "./pages/Memory";
import { ConflictsPage } from "./pages/Conflicts";

const TITLES: Record<string, string> = {
  "/app": "Overview",
  "/app/ingest": "Add to memory",
  "/app/explore": "Explorer",
  "/app/graph": "Graph",
  "/app/ask": "Ask",
  "/app/memory": "Memory",
  "/app/conflicts": "Conflicts",
};

export function App() {
  const { path } = useRouter();
  useEffect(() => {
    document.title = path.startsWith("/app") ? `${TITLES[path] || "MemoryMesh"} · MemoryMesh` : "MemoryMesh — Understand any codebase. Remember why it works.";
  }, [path]);

  if (!path.startsWith("/app")) {
    return (
      <>
        <Home />
        <SourceDrawer />
        <Toasts />
      </>
    );
  }
  let page: ReactNode;
  switch (path) {
    case "/app/ingest":
      page = <IngestPage />;
      break;
    case "/app/explore":
      page = <ExplorerPage />;
      break;
    case "/app/graph":
      page = <GraphPage />;
      break;
    case "/app/ask":
      page = <AskPage />;
      break;
    case "/app/memory":
      page = <MemoryPage />;
      break;
    case "/app/conflicts":
      page = <ConflictsPage />;
      break;
    default:
      page = <OverviewPage />;
  }
  return <Shell>{page}</Shell>;
}

function ProjectPicker() {
  const { projects, project, projectId, setProjectId } = useWorkspace();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const repos = projects.filter((p) => p.kind === "repository");
  const knowledge = projects.filter((p) => p.kind === "knowledge");
  const name = project ? (project.repo ? project.repo.metadata?.full_name || project.project_id.replace(/^repo:(local\/)?/, "") : project.name) : projectId || "No workspace";
  return (
    <div className="project-picker" ref={box}>
      <button className="project-btn" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {project?.kind === "repository" ? <Icon.Github /> : <Icon.Layers />}
        <span className="name">{name}</span>
        <span className="kind">{project?.kind === "repository" ? "repository" : "knowledge"}</span>
        <Icon.Chevron />
      </button>
      {open ? (
        <div className="menu" role="listbox" aria-label="Workspaces">
          {repos.length ? <div className="menu-label">Repositories</div> : null}
          {repos.map((p) => (
            <button
              key={p.project_id}
              role="option"
              aria-selected={p.project_id === projectId}
              className="menu-item"
              onClick={() => {
                setProjectId(p.project_id);
                setOpen(false);
              }}
            >
              <Icon.Github />
              <span style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{p.repo?.metadata?.full_name || p.project_id.replace(/^repo:/, "")}</div>
                <div className="meta">
                  {fmtNum(p.stats.facts_current)} facts · mapped {ago(p.repo?.updated_at)}
                </div>
              </span>
              {p.project_id === projectId ? <Icon.Check /> : null}
            </button>
          ))}
          {knowledge.length ? <div className="menu-label">Team knowledge</div> : null}
          {knowledge.map((p) => (
            <button
              key={p.project_id}
              role="option"
              aria-selected={p.project_id === projectId}
              className="menu-item"
              onClick={() => {
                setProjectId(p.project_id);
                setOpen(false);
              }}
            >
              <Icon.Layers />
              <span style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 700 }}>{p.name}</div>
                <div className="meta">
                  {fmtNum(p.stats.facts_current)} current facts · {p.stats.conflicts_open} open conflicts
                </div>
              </span>
              {p.project_id === projectId ? <Icon.Check /> : null}
            </button>
          ))}
          <div className="divider" style={{ margin: "6px 0" }} />
          <Link to="/app/ingest" className="menu-item" onClick={() => setOpen(false)} style={{ color: "var(--blue)", fontWeight: 700 }}>
            <Icon.Plus /> Map a new repository
          </Link>
        </div>
      ) : null}
    </div>
  );
}

function Shell({ children }: { children: ReactNode }) {
  const { path } = useRouter();
  const { project, health, loadError, loaded } = useWorkspace();
  const [navOpen, setNavOpen] = useState(false);
  useEffect(() => setNavOpen(false), [path]);
  const isRepo = project?.kind === "repository";
  const readOnly = !!health?.read_only;
  const nav = [
    { to: "/app", label: "Overview", icon: <Icon.Overview /> },
    ...(readOnly ? [] : [{ to: "/app/ingest", label: "Add to memory", icon: <Icon.Plus /> }]),
    ...(isRepo ? [{ to: "/app/explore", label: "Explorer", icon: <Icon.Folder /> }] : []),
    { to: "/app/graph", label: "Graph", icon: <Icon.Graph /> },
    { to: "/app/ask", label: "Ask", icon: <Icon.Ask /> },
    { to: "/app/memory", label: "Memory", icon: <Icon.Clock /> },
    { to: "/app/conflicts", label: "Conflicts", icon: <Icon.Conflict />, badge: project?.stats.conflicts_open || 0 },
  ];
  return (
    <div className="app">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <button className="mobile-nav-btn" aria-label={navOpen ? "Close menu" : "Open menu"} aria-expanded={navOpen} onClick={() => setNavOpen((o) => !o)}>
          {navOpen ? <Icon.Close /> : <Icon.Menu />}
        </button>
        <Link to="/" className="brand" aria-label="MemoryMesh home">
          <Icon.Logo className="brand-mark" />
          <span className="hide-xs">MemoryMesh</span>
        </Link>
        <span className="sep" />
        <ProjectPicker />
        <div className="topbar-right">
          {health ? (
            <span className={health.chain_verified ? "chain-ok" : "chain-ok chain-bad"} title="Every change is hash-chained. This checks the chain end to end.">
              <span className="hide-sm">{health.chain_verified ? "Ledger verified" : `Ledger broken at #${health.chain_bad_seq}`}</span>
            </span>
          ) : null}
          <span className="hide-sm">v{health?.version || "—"}</span>
        </div>
      </header>
      <div className="workspace">
        <nav className={navOpen ? "sidenav open" : "sidenav"} aria-label="Workspace">
          {nav.map((n) => (
            <Link key={n.to} to={n.to} className="navlink" aria-current={path === n.to ? "page" : undefined}>
              {n.icon}
              {n.label}
              {n.badge ? <span className="badge" aria-label={`${n.badge} open`}>{n.badge}</span> : null}
            </Link>
          ))}
          <div className="foot">
            {readOnly ? "Public read-only demo. Atlas data resets on restart." : "Local-first. One SQLite file on this machine."}
            <br />
            {health?.gemini ? "Gemini synthesis on." : "No paid APIs in use."}
          </div>
        </nav>
        <main className="main" id="main" tabIndex={-1}>
          {readOnly ? (
            <div className="alert alert-info" role="note" style={{ marginBottom: 16 }}>
              Read-only demo with the fictional Atlas team. Browse the graph, ask questions and travel through time. Changes such as resolving a conflict are turned off here; run MemoryMesh locally to try them.
            </div>
          ) : null}
          {loadError ? (
            <div className="alert alert-error" role="alert">
              {loadError}
            </div>
          ) : !loaded ? null : (
            children
          )}
        </main>
      </div>
      <SourceDrawer />
      <Toasts />
    </div>
  );
}
