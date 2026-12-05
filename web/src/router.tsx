import { createContext, useCallback, useContext, useEffect, useState, type AnchorHTMLAttributes, type ReactNode } from "react";

interface Loc {
  path: string;
  search: URLSearchParams;
}

interface RouterValue extends Loc {
  navigate: (to: string, opts?: { replace?: boolean }) => void;
}

const RouterCtx = createContext<RouterValue | null>(null);

function read(): Loc {
  return { path: window.location.pathname || "/", search: new URLSearchParams(window.location.search) };
}

export function RouterProvider({ children }: { children: ReactNode }) {
  const [loc, setLoc] = useState<Loc>(read);
  useEffect(() => {
    const onPop = () => setLoc(read());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const navigate = useCallback((to: string, opts?: { replace?: boolean }) => {
    const current = window.location.pathname + window.location.search;
    if (to !== current) {
      if (opts?.replace) window.history.replaceState(null, "", to);
      else window.history.pushState(null, "", to);
    }
    const next = read();
    setLoc(next);
    if (!to.includes("#") && !opts?.replace) window.scrollTo({ top: 0 });
  }, []);
  return <RouterCtx.Provider value={{ ...loc, navigate }}>{children}</RouterCtx.Provider>;
}

export function useRouter(): RouterValue {
  const v = useContext(RouterCtx);
  if (!v) throw new Error("RouterProvider missing");
  return v;
}

/** Read/write one query parameter without losing the others. */
export function useQueryParam(name: string, fallback = ""): [string, (v: string) => void] {
  const { search, path, navigate } = useRouter();
  const value = search.get(name) ?? fallback;
  const set = useCallback(
    (v: string) => {
      const next = new URLSearchParams(window.location.search);
      if (v) next.set(name, v);
      else next.delete(name);
      const s = next.toString();
      navigate(`${path}${s ? `?${s}` : ""}`, { replace: true });
    },
    [name, path, navigate],
  );
  return [value, set];
}

export function Link({ to, children, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { to: string }) {
  const { navigate, path } = useRouter();
  const target = to.split("?")[0];
  return (
    <a
      href={to}
      aria-current={rest["aria-current"] ?? (target === path ? "page" : undefined)}
      {...rest}
      onClick={(e) => {
        rest.onClick?.(e);
        if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
        if (to.startsWith("http") || to.startsWith("/api/")) return;
        e.preventDefault();
        navigate(to);
      }}
    >
      {children}
    </a>
  );
}
