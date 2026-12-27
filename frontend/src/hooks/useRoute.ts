import { useCallback, useEffect, useState } from "react";

export interface RouteInfo {
  path: string;
  navigate: (to: string, opts?: { replace?: boolean }) => void;
  params: Record<string, string>;
}

function readPath(): string {
  if (typeof window === "undefined") return "/";
  return window.location.pathname || "/";
}

/** Minimal history-based router (no dependency): supports back/forward and deep links. */
export function useRoute(): RouteInfo {
  const [path, setPath] = useState<string>(readPath);

  useEffect(() => {
    const onPop = () => setPath(readPath());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = useCallback((to: string, opts?: { replace?: boolean }) => {
    if (to === readPath()) return;
    if (opts?.replace) window.history.replaceState({}, "", to);
    else window.history.pushState({}, "", to);
    setPath(to);
    window.scrollTo({ top: 0, behavior: "auto" });
  }, []);

  const params: Record<string, string> = {};
  const m = /^\/projects\/([^/]+)(\/brief)?\/?$/.exec(path);
  if (m) {
    params.projectId = decodeURIComponent(m[1]);
    if (m[2]) params.view = "brief";
  }
  const c = /^\/c\/([^/]+)\/?$/.exec(path);
  if (c) params.token = decodeURIComponent(c[1]);
  return { path, navigate, params };
}
