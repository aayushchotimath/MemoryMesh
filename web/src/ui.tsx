import { Fragment, useEffect, useMemo, useRef, type ReactNode } from "react";
import { get, type Fact } from "./api";
import { Icon } from "./icons";
import { fmtDate, fmtTs, OUTCOME_COPY, parseSourceRef, scopeText, statusGroup, STATUS_WORD, useAsync } from "./lib";
import { useWorkspace } from "./workspace";

export function PageHead({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div className="intro">
        <h1 className="t-h1">{title}</h1>
        {intro ? <p>{intro}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </div>
  );
}

export function Panel({ title, sub, action, children, tight, id }: { title?: ReactNode; sub?: ReactNode; action?: ReactNode; children: ReactNode; tight?: boolean; id?: string }) {
  return (
    <section className="panel" id={id} aria-label={typeof title === "string" ? title : undefined}>
      {title ? (
        <div className="panel-head">
          <div>
            <h2>{title}</h2>
            {sub ? <div className="sub">{sub}</div> : null}
          </div>
          {action}
        </div>
      ) : null}
      <div className={tight ? "panel-body tight" : "panel-body"}>{children}</div>
    </section>
  );
}

export function StatusMark({ status }: { status: string }) {
  const g = statusGroup(status);
  return <span className={`mark mark-${g}`}>{STATUS_WORD[status] || status}</span>;
}

export function Stats({ items }: { items: { v: ReactNode; k: string; d?: ReactNode }[] }) {
  return (
    <div className="stats" style={{ ["--cols" as string]: items.length }}>
      {items.map((it) => (
        <div className="stat" key={it.k}>
          <div className="v">{it.v}</div>
          <div className="k">{it.k}</div>
          {it.d ? <div className="d">{it.d}</div> : null}
        </div>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { id: T; label: ReactNode }[]; label: string }) {
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {items.map((it) => (
        <button key={it.id} role="tab" className="tab" aria-selected={value === it.id} onClick={() => onChange(it.id)}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function Seg<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { id: T; label: ReactNode }[]; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {items.map((it) => (
        <button key={it.id} type="button" aria-pressed={value === it.id} onClick={() => onChange(it.id)}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="alert alert-error" role="alert">
      <Icon.Alert style={{ marginTop: 3, flex: "none" }} />
      <div style={{ flex: 1 }}>{error}</div>
      {onRetry ? (
        <button className="btn btn-sm btn-quiet" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div style={{ display: "grid", gap: 10, padding: 18 }} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height: 16, width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

/** A file reference. In a repository workspace it opens the source viewer. */
export function SourceRef({ src: raw, label }: { src: string; label?: string }) {
  const { project, openSource } = useWorkspace();
  const isRepo = project?.kind === "repository";
  const parsed = parseSourceRef(raw);
  const looksLocal = isRepo && !/^[a-z]+:\/\//i.test(parsed.path);
  if (!looksLocal) {
    return <span className="srcref plain">{label || raw}</span>;
  }
  return (
    <button type="button" className="srcref" onClick={() => openSource(parsed)} title="Open source">
      {label || raw}
    </button>
  );
}

function SourcesLine({ fact }: { fact: Fact }) {
  const ev = fact.evidence?.[0];
  if (!ev) return <span className="t-muted">no source</span>;
  const ref = ev.source_location && /^L\d/.test(ev.source_location) ? `${ev.source_uri}:${ev.source_location}` : ev.source_uri;
  return (
    <span className="row" style={{ gap: 6 }}>
      <SourceRef src={ref} />
      {fact.evidence.length > 1 ? <span className="t-muted">+{fact.evidence.length - 1} more</span> : null}
    </span>
  );
}

export function FactRow({ fact, onOpen, right }: { fact: Fact; onOpen?: (f: Fact) => void; right?: ReactNode }) {
  const g = statusGroup(fact.status);
  return (
    <div className={`fact is-${g}`}>
      <div style={{ minWidth: 0 }}>
        <div className="fact-line">
          <span className="s">{fact.subject_label}</span> <span className="p">{fact.predicate_label}</span> <span className="o">{fact.object_label}</span>
        </div>
        <div className="fact-meta" style={{ marginTop: 6 }}>
          <StatusMark status={fact.status} />
          <span className="time-valid" title="True in the world">
            True {fmtDate(fact.valid_from)} → {fmtDate(fact.valid_to)}
          </span>
          <span className="time-recorded" title="Known to MemoryMesh">
            Recorded {fmtTs(fact.recorded_at)}
          </span>
          <span>{scopeText(fact.scope)}</span>
          <SourcesLine fact={fact} />
        </div>
      </div>
      <div className="row" style={{ alignSelf: "center" }}>
        {right}
        {onOpen ? (
          <button className="btn btn-sm btn-quiet" onClick={() => onOpen(fact)}>
            Trace source
          </button>
        ) : null}
      </div>
    </div>
  );
}

export function OutcomeLine({ outcome, reason }: { outcome: string; reason?: string }) {
  const c = OUTCOME_COPY[outcome] || { word: outcome, tone: "grey", line: "" };
  const tag = c.tone === "grey" ? "tag" : `tag tag-${c.tone}`;
  return (
    <div className="row" style={{ alignItems: "baseline", gap: 10 }}>
      <span className={tag} style={{ fontWeight: 700 }}>
        {c.word}
      </span>
      <span className="t-small t-soft">{reason || c.line}</span>
    </div>
  );
}

/* ---------- Tiny, safe markdown for backend answers ---------- */

function inline(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) out.push(<strong key={`${key}-${i++}`}>{inline(tok.slice(2, -2), `${key}-b${i}`)}</strong>);
    else {
      const body = tok.slice(1, -1);
      const refs = body.split(/,\s*/);
      if (refs.every((r) => /:L\d+/.test(r))) {
        out.push(
          <Fragment key={`${key}-${i++}`}>
            {refs.map((r, j) => (
              <Fragment key={j}>
                {j ? " " : ""}
                <SourceRef src={r} />
              </Fragment>
            ))}
          </Fragment>,
        );
      } else out.push(<code key={`${key}-${i++}`}>{body}</code>);
    }
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text }: { text: string }) {
  const blocks = useMemo(() => {
    const lines = (text || "").replace(/\r/g, "").split("\n");
    const out: ReactNode[] = [];
    let list: string[] = [];
    let quote: string[] = [];
    let para: string[] = [];
    let code: string[] | null = null;
    const flush = () => {
      if (para.length) out.push(<p key={`p${out.length}`}>{inline(para.join(" "), `p${out.length}`)}</p>);
      if (list.length)
        out.push(
          <ul key={`u${out.length}`}>
            {list.map((l, i) => (
              <li key={i}>{inline(l, `l${out.length}-${i}`)}</li>
            ))}
          </ul>,
        );
      if (quote.length) out.push(<blockquote key={`q${out.length}`}>{inline(quote.join(" "), `q${out.length}`)}</blockquote>);
      para = [];
      list = [];
      quote = [];
    };
    for (const raw of lines) {
      const line = raw.trimEnd();
      if (line.trim().startsWith("```")) {
        if (code) {
          out.push(
            <pre key={`c${out.length}`} className="inset mono" style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>
              {code.join("\n")}
            </pre>,
          );
          code = null;
        } else {
          flush();
          code = [];
        }
        continue;
      }
      if (code) {
        code.push(raw);
        continue;
      }
      if (!line.trim()) {
        flush();
        continue;
      }
      const li = /^\s*[-*]\s+(.*)$/.exec(line);
      if (li) {
        if (para.length || quote.length) flush();
        list.push(li[1]);
        continue;
      }
      const q = /^>\s?(.*)$/.exec(line);
      if (q) {
        if (para.length || list.length) flush();
        quote.push(q[1]);
        continue;
      }
      const h = /^#{1,4}\s+(.*)$/.exec(line);
      if (h) {
        flush();
        out.push(
          <p key={`h${out.length}`}>
            <strong>{inline(h[1], `h${out.length}`)}</strong>
          </p>,
        );
        continue;
      }
      if (list.length) {
        list[list.length - 1] += ` ${line.trim()}`;
        continue;
      }
      para.push(line.trim());
    }
    flush();
    return out;
  }, [text]);
  return <>{blocks}</>;
}

/* ---------- Source viewer drawer ---------- */

interface SourceResp {
  file: { file_path: string; language: string; file_kind: string; size_bytes: number; symbol_count: number; commit_sha: string };
  lines: { n: number; text: string | null }[];
  covered_lines: number;
  symbols: { name: string; start_line: number; end_line: number; kind: string }[];
}

export function SourceView({ path, start, end, height }: { path: string; start?: number; end?: number; height?: number | string }) {
  const { projectId } = useWorkspace();
  const st = useAsync(() => get<SourceResp>("/repo/source", { project: projectId, path }), [projectId, path]);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!st.data || !start || !box.current) return;
    const el = box.current.querySelector<HTMLElement>(`[data-ln="${start}"]`);
    if (el) box.current.scrollTop = Math.max(0, el.offsetTop - 80);
  }, [st.data, start]);
  if (st.loading) return <Loading rows={8} />;
  if (st.error) return <div style={{ padding: 16 }}><ErrorBox error={st.error} onRetry={st.reload} /></div>;
  const d = st.data!;
  const rows: ReactNode[] = [];
  let gapStart = 0;
  d.lines.forEach((ln, idx) => {
    const missing = ln.text === null || ln.text === undefined;
    if (missing) {
      if (!gapStart) gapStart = ln.n;
      const next = d.lines[idx + 1];
      if (!next || (next.text !== null && next.text !== undefined)) {
        rows.push(
          <div className="code-line gap" key={`g${gapStart}`}>
            <span className="ln">⋯</span>
            <span className="tx">
              Lines {gapStart}–{ln.n} aren't in the index
            </span>
          </div>,
        );
        gapStart = 0;
      }
      return;
    }
    const hit = start && ln.n >= start && ln.n <= (end || start);
    rows.push(
      <div className={hit ? "code-line hit" : "code-line"} key={ln.n} data-ln={ln.n}>
        <span className="ln">{ln.n}</span>
        <span className="tx">{ln.text || " "}</span>
      </div>,
    );
  });
  return (
    <div>
      <div className="row-between" style={{ padding: "10px 16px", borderBottom: "1px solid var(--line)" }}>
        <div className="row t-small">
          <span className="tag">{d.file.language || d.file.file_kind}</span>
          <span className="t-muted">{d.file.symbol_count} symbols · {(d.file.size_bytes / 1024).toFixed(1)} KB · commit {d.file.commit_sha?.slice(0, 10)}</span>
        </div>
      </div>
      <div className="code" ref={box} style={{ maxHeight: height ?? "calc(100dvh - 190px)" }}>
        {rows.length ? rows : <Empty title="Nothing indexed for this file">It may be a binary, generated or very large file.</Empty>}
      </div>
    </div>
  );
}

export function SourceDrawer() {
  const { source, openSource } = useWorkspace();
  useEffect(() => {
    if (!source) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && openSource(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [source, openSource]);
  if (!source) return null;
  return (
    <div role="dialog" aria-modal="true" aria-label={`Source of ${source.path}`} style={{ position: "fixed", inset: 0, zIndex: 60 }}>
      <div onClick={() => openSource(null)} style={{ position: "absolute", inset: 0, background: "rgba(10,10,10,0.28)", animation: "toast-in 200ms var(--ease)" }} />
      <div
        style={{
          position: "absolute",
          top: 0,
          right: 0,
          bottom: 0,
          width: "min(860px, 100vw)",
          background: "var(--paper)",
          boxShadow: "var(--pop)",
          display: "flex",
          flexDirection: "column",
          animation: "drawer-in 320ms var(--ease)",
        }}
      >
        <div className="row-between" style={{ padding: "12px 16px", borderBottom: "1px solid var(--line)", background: "var(--frame)", color: "#fff" }}>
          <div className="row" style={{ minWidth: 0, gap: 8 }}>
            <Icon.File />
            <span className="mono" style={{ fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {source.path}
              {source.start ? `:L${source.start}${source.end && source.end !== source.start ? `–L${source.end}` : ""}` : ""}
            </span>
          </div>
          <button className="btn btn-sm" style={{ background: "transparent", color: "#fff", border: "1px solid #3a3a3a" }} onClick={() => openSource(null)} autoFocus>
            <Icon.Close /> Close
          </button>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <SourceView path={source.path} start={source.start} end={source.end} />
        </div>
      </div>
      <style>{`@keyframes drawer-in { from { transform: translateX(24px); opacity: 0 } to { transform: none; opacity: 1 } }`}</style>
    </div>
  );
}

export function Toasts() {
  const { toasts } = useWorkspace();
  return (
    <div className="toast-wrap" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.kind === "error" ? "error" : ""}`}>
          {t.text}
        </div>
      ))}
    </div>
  );
}

export function Bar({ label, value, max = 1, color }: { label: string; value: number; max?: number; color?: string }) {
  const pct = Math.max(0, Math.min(1, value / (max || 1)));
  return (
    <div className="bar-row">
      <span className="t-muted">{label}</span>
      <span className="track">
        <span className="fill" style={{ display: "block", width: "100%", transform: `scaleX(${pct})`, background: color }} />
      </span>
      <span className="val">{value.toFixed(2)}</span>
    </div>
  );
}
