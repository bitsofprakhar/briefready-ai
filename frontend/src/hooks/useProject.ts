import { useCallback, useEffect, useRef, useState } from "react";
import { getProject, streamProjectEvents } from "../services/api";
import { ApiError, type ProjectEvent, type ProjectState, type StageReport } from "../types/analysis";

export type ConnectionState = "connecting" | "live" | "reconnecting" | "polling" | "offline";

export { PIPELINE_STAGES as PIPELINE_STAGE_LIST } from "../utils/stages";

interface Options {
  projectId: string | null;
  /** Start the live stream when the project has an analysis in progress or is loaded. */
  enabled?: boolean;
}

/**
 * Loads a persistent project and keeps it in sync via SSE (fetch stream with the owner key).
 * - Reconnects with exponential backoff, resuming from the last event id.
 * - Falls back to polling after repeated stream failures.
 * - Refetches project state on reconnect / sync_required / key events so the UI is always consistent.
 */
export function useProject({ projectId, enabled = true }: Options) {
  const [state, setState] = useState<ProjectState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const [lastEvent, setLastEvent] = useState<ProjectEvent | null>(null);
  const [stages, setStages] = useState<StageReport[]>([]);
  const lastIdRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const stateRef = useRef<ProjectState | null>(null);
  const failuresRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const refresh = useCallback(async (): Promise<ProjectState | null> => {
    if (!projectId) return null;
    try {
      const next = await getProject(projectId);
      if (!mountedRef.current) return next;
      setState(next);
      setError(null);
      return next;
    } catch (err) {
      if (!mountedRef.current) return null;
      if (err instanceof ApiError) setError(err);
      else setError(new ApiError(0, { code: "network_error", message: "Could not load the project.", retryable: true, details: {} }));
      return null;
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [projectId]);

  // Initial load
  useEffect(() => {
    mountedRef.current = true;
    setLoading(true);
    setState(null);
    setError(null);
    setStages([]);
    lastIdRef.current = 0;
    failuresRef.current = 0;
    if (!projectId) {
      setLoading(false);
      return;
    }
    void refresh();
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
    };
  }, [projectId, refresh]);

  const analysisStatus = state?.analysis_status ?? "none";
  const shouldStream = enabled && Boolean(projectId) && !error && analysisStatus !== "none";

  // SSE stream with reconnect + polling fallback
  useEffect(() => {
    if (!shouldStream || !projectId) return;
    let cancelled = false;
    let pollTimer: number | null = null;

    const startPolling = () => {
      if (pollTimer !== null) return;
      setConnection("polling");
      pollTimer = window.setInterval(() => {
        void refresh();
      }, 5000);
    };
    const stopPolling = () => {
      if (pollTimer !== null) {
        window.clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const connect = async () => {
      if (cancelled) return;
      const controller = new AbortController();
      abortRef.current = controller;
      setConnection((c) => (c === "live" ? "reconnecting" : failuresRef.current > 0 ? "reconnecting" : "connecting"));
      try {
        await streamProjectEvents(projectId, {
          after: lastIdRef.current,
          signal: controller.signal,
          onOpen: () => {
            failuresRef.current = 0;
            stopPolling();
            if (!cancelled) setConnection("live");
            // Resync state after (re)connect so nothing was missed.
            void refresh();
          },
          onEvent: (event) => {
            if (cancelled) return;
            if (event.id && event.id <= lastIdRef.current) return; // dedupe
            if (event.id) lastIdRef.current = event.id;
            setLastEvent(event);
            const t = event.type;
            if (t === "analysis_started") {
              setStages([]);
            } else if (t === "stage_completed" && event.payload && typeof event.payload === "object") {
              const stage = (event.payload as { stage?: StageReport }).stage;
              if (stage && stage.stage) {
                setStages((prev) => [...prev.filter((s) => s.stage !== stage.stage), stage]);
              }
            }
            if (t === "sync_required" || t === "analysis_started" || t === "analysis_completed" || t === "analysis_failed"
              || t === "questions_updated" || t === "round_updated" || t === "brief_version_created" || t === "answer_received") {
              void refresh();
            }
          },
        });
        // Stream ended normally (max duration / server close): reconnect.
        if (!cancelled) {
          setConnection("reconnecting");
          window.setTimeout(() => void connect(), 500);
        }
      } catch (err) {
        if (cancelled || (err as Error).name === "AbortError") return;
        failuresRef.current += 1;
        if (failuresRef.current >= 3) {
          setConnection("polling");
          startPolling();
          // Still retry the stream occasionally to recover from polling mode.
          window.setTimeout(() => void connect(), 15000);
        } else {
          setConnection(navigator.onLine === false ? "offline" : "reconnecting");
          const delay = Math.min(15000, 1000 * 2 ** (failuresRef.current - 1));
          window.setTimeout(() => void connect(), delay);
        }
      }
    };
    void connect();

    const onOnline = () => {
      if (!cancelled) {
        failuresRef.current = 0;
        void refresh();
      }
    };
    const onOffline = () => {
      if (!cancelled) setConnection("offline");
    };
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      cancelled = true;
      stopPolling();
      abortRef.current?.abort();
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [projectId, shouldStream, refresh]);

  return { state, setState, loading, error, refresh, connection, lastEvent, stages };
}
