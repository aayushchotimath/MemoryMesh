import { useCallback, useEffect, useRef, useState } from "react";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** 12 Oct 2026 */
export function fmtDate(v?: string | null): string {
  if (!v) return "open";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v);
  if (!m) return v;
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

/** 13 Oct 2026, 09:30 UTC */
export function fmtTs(v?: string | null): string {
  if (!v) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(v);
  if (!m) return fmtDate(v);
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}, ${m[4]}:${m[5]} UTC`;
}

export function fmtNum(n?: number | null): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("en-GB").format(n);
}

export function ago(v?: string | null): string {
  if (!v) return "";
  const t = Date.parse(v);
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)} d ago`;
  return fmtDate(v);
}

export function short(sha?: string | null, n = 10): string {
  return sha ? sha.slice(0, n) : "—";
}

export function statusGroup(status: string): "current" | "contested" | "history" | "retracted" {
  if (status === "contested") return "contested";
  if (status === "retracted" || status === "rejected") return "retracted";
  if (status === "superseded" || status === "expired") return "history";
  return "current";
}

export const STATUS_WORD: Record<string, string> = {
  asserted: "Current",
  confirmed: "Confirmed",
  contested: "Contested",
  superseded: "Superseded",
  retracted: "Retracted",
  expired: "Expired",
  rejected: "Rejected",
};

export const OUTCOME_COPY: Record<string, { word: string; tone: string; line: string }> = {
  ADD: { word: "Added", tone: "blue", line: "New fact. Nothing overlapped it." },
  SUPERSEDE: { word: "Superseded", tone: "violet", line: "Replaced an older fact. The old one is kept as history." },
  COEXIST: { word: "Coexists", tone: "blue", line: "Different subject or scope, so both facts stay current." },
  CONFLICT: { word: "Conflict", tone: "amber", line: "Disagrees with a current fact. Both are kept for review." },
  REJECT: { word: "Rejected", tone: "red", line: "No source attached, so it wasn't recorded." },
  DUPLICATE: { word: "Duplicate", tone: "grey", line: "Already recorded. Nothing changed." },
};

export function scopeText(scope?: Record<string, string> | null): string {
  if (!scope || !Object.keys(scope).length) return "all environments";
  return Object.entries(scope)
    .map(([k, v]) => (k === "env" ? v : `${k} ${v}`))
    .join(" · ");
}

/** Split "src/a.py:L10-L20" into path and line range. */
export function parseSourceRef(ref: string): { path: string; start?: number; end?: number } {
  const m = /^(.*?):L(\d+)(?:-L?(\d+))?$/.exec(ref.trim());
  if (!m) return { path: ref.trim() };
  return { path: m[1], start: Number(m[2]), end: m[3] ? Number(m[3]) : Number(m[2]) };
}

export function shortLabel(label: string, max = 42): string {
  const tail = label.includes("::") ? label.split("::").pop()! : label;
  return tail.length > max ? `${tail.slice(0, max - 1)}…` : tail;
}

export interface AsyncState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
  setData: (d: T | null) => void;
}

/** Run an async loader whenever deps change; ignore stale responses. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[], enabled = true): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(enabled);
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    fn()
      .then((d) => {
        if (id === seq.current) setData(d);
      })
      .catch((e: Error) => {
        if (id === seq.current) setError(e.message || "Something went wrong.");
      })
      .finally(() => {
        if (id === seq.current) setLoading(false);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, enabled]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload, setData };
}

export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export const LANG_COLORS: Record<string, string> = {
  python: "#1364E2",
  javascript: "#E8B10C",
  typescript: "#2F74C0",
  go: "#00A4C6",
  java: "#B54708",
  markdown: "#8A8A8A",
  yaml: "#8A56E8",
  json: "#3D3D3D",
  toml: "#6B6B6B",
  rst: "#A3A3A3",
  text: "#BDBDBD",
  dockerfile: "#0F52BD",
  shell: "#067647",
};

export function langColor(lang: string, i = 0): string {
  return LANG_COLORS[lang] || ["#0A0A0A", "#6B6B6B", "#A3A3A3", "#D1D5DB"][i % 4];
}
