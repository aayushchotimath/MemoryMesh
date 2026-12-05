import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { get, type Project } from "./api";

interface Health {
  version: string;
  db: string;
  chain_verified: boolean;
  chain_bad_seq: number | null;
  gemini: boolean;
  github_token: boolean;
  default_project: string;
  read_only?: boolean;
}

interface Toast {
  id: number;
  text: string;
  kind: "ok" | "error";
}

interface SourceTarget {
  path: string;
  start?: number;
  end?: number;
}

interface WorkspaceValue {
  projects: Project[];
  project: Project | null;
  projectId: string;
  setProjectId: (id: string) => void;
  health: Health | null;
  refresh: () => Promise<void>;
  loaded: boolean;
  loadError: string | null;
  toast: (text: string, kind?: "ok" | "error") => void;
  toasts: Toast[];
  source: SourceTarget | null;
  openSource: (t: SourceTarget | null) => void;
}

const Ctx = createContext<WorkspaceValue | null>(null);
const KEY = "memorymesh.project";

function readStored(): string {
  try {
    return window.localStorage.getItem(KEY) || "";
  } catch {
    return "";
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectIdState] = useState<string>(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("project");
    if (fromUrl) {
      try {
        window.localStorage.setItem(KEY, fromUrl);
      } catch {
        /* storage unavailable */
      }
    }
    return fromUrl || readStored();
  });
  const [health, setHealth] = useState<Health | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [source, setSource] = useState<SourceTarget | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [p, h] = await Promise.all([get<{ projects: Project[]; default: string }>("/projects"), get<Health>("/health")]);
      setProjects(p.projects);
      setHealth(h);
      setLoadError(null);
      setProjectIdState((cur) => (cur && p.projects.some((x) => x.project_id === cur) ? cur : p.projects[0]?.project_id || p.default));
    } catch (e) {
      setLoadError((e as Error).message);
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const setProjectId = useCallback((id: string) => {
    setProjectIdState(id);
    setSource(null);
    try {
      window.localStorage.setItem(KEY, id);
    } catch {
      /* storage can be unavailable; the choice still applies for this visit */
    }
  }, []);

  const toast = useCallback((text: string, kind: "ok" | "error" = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 6000 : 3800);
  }, []);

  const project = useMemo(() => projects.find((p) => p.project_id === projectId) || null, [projects, projectId]);

  const value: WorkspaceValue = {
    projects,
    project,
    projectId,
    setProjectId,
    health,
    refresh,
    loaded,
    loadError,
    toast,
    toasts,
    source,
    openSource: setSource,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWorkspace(): WorkspaceValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("WorkspaceProvider missing");
  return v;
}
