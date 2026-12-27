import {
  ApiError,
  type AnalysisResponse,
  type ApiErrorDetail,
  type BriefVersionInfo,
  type ClarificationRoundInfo,
  type ClientRoundView,
  type HealthResponse,
  type ProjectEvent,
  type ProjectState,
  type ProjectSummary,
  type RoundQuestionInfo,
  type ShareTokenInfo,
  type SourceSummary,
  type StageReport,
} from "../types/analysis";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const OWNER_KEY_STORAGE = "briefready.owner_key";

export interface AnalyzeCallbacks {
  onStage?: (stage: StageReport) => void;
}

// --------------------------------------------------------------------------- owner key (no login)

export function getOwnerKey(): string | null {
  try {
    return localStorage.getItem(OWNER_KEY_STORAGE);
  } catch {
    return null;
  }
}

export function setOwnerKey(key: string): void {
  try {
    localStorage.setItem(OWNER_KEY_STORAGE, key);
  } catch {
    // storage unavailable (private mode) — the key still lives in memory for this tab
  }
}

export function clearOwnerKey(): void {
  try {
    localStorage.removeItem(OWNER_KEY_STORAGE);
  } catch {
    // ignore
  }
}

function authHeaders(ownerKey?: string | null): Record<string, string> {
  const key = ownerKey ?? getOwnerKey();
  return key ? { Authorization: `Bearer ${key}` } : {};
}

function parseRetryAfter(res: Response): number | undefined {
  const raw = res.headers.get("Retry-After");
  if (!raw) return undefined;
  const n = Number(raw);
  return Number.isFinite(n) ? n : undefined;
}

async function errorFromResponse(res: Response): Promise<ApiError> {
  let detail: ApiErrorDetail;
  try {
    const body = await res.json();
    if (body && body.error && typeof body.error.message === "string") {
      detail = body.error as ApiErrorDetail;
    } else {
      detail = { code: "unexpected_response", message: "The server returned an unexpected response.", retryable: true, details: {} };
    }
  } catch {
    detail = { code: "unexpected_response", message: "The server returned an unreadable response.", retryable: true, details: {} };
  }
  return new ApiError(res.status, detail, parseRetryAfter(res));
}

function networkError(message = "Could not reach the BriefReady AI service. Check your connection and try again."): ApiError {
  return new ApiError(0, { code: "network_error", message, retryable: true, details: {} });
}

async function request<T>(path: string, init: RequestInit = {}, ownerKey?: string | null): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { ...(init.headers as Record<string, string> | undefined), ...authHeaders(ownerKey) },
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw networkError();
  }
  if (!res.ok) throw await errorFromResponse(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// --------------------------------------------------------------------------- legacy stateless analyze

/**
 * POST /api/analyze with `Accept: application/x-ndjson`.
 * The backend streams a `stage` event ONLY after each stage truly completes,
 * then a final `result` or `error` event. If the server/proxy does not stream
 * NDJSON (e.g. returns plain JSON), that JSON is accepted as the result.
 */
export async function analyzeRequest(
  text: string,
  callbacks: AnalyzeCallbacks = {},
  signal?: AbortSignal,
): Promise<AnalysisResponse> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/analyze`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/x-ndjson",
      },
      body: JSON.stringify({ text }),
      signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw networkError();
  }

  if (!res.ok) {
    throw await errorFromResponse(res);
  }

  const contentType = res.headers.get("content-type") || "";
  if (!contentType.includes("ndjson") || !res.body) {
    // Non-streaming fallback: plain JSON AnalysisResponse
    const body = await res.json().catch(() => null);
    if (body && typeof body.request_id === "string" && body.project) {
      return body as AnalysisResponse;
    }
    throw new ApiError(502, {
      code: "unexpected_response",
      message: "The server returned an unexpected response format. Please retry.",
      retryable: true,
      details: {},
    });
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: AnalysisResponse | null = null;

  const handleLine = (line: string) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let event: { type?: string; stage?: StageReport; data?: AnalysisResponse; error?: ApiErrorDetail };
    try {
      event = JSON.parse(trimmed);
    } catch {
      return; // ignore partial/corrupt line fragments
    }
    if (event.type === "stage" && event.stage) {
      callbacks.onStage?.(event.stage);
    } else if (event.type === "result" && event.data) {
      result = event.data;
    } else if (event.type === "error" && event.error) {
      throw new ApiError(502, event.error);
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx = buffer.indexOf("\n");
      while (idx !== -1) {
        const line = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 1);
        handleLine(line);
        idx = buffer.indexOf("\n");
      }
    }
    if (buffer.trim()) handleLine(buffer);
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(0, {
      code: "network_error",
      message: "The connection was interrupted while analysing the request. Your text is safe — please retry.",
      retryable: true,
      details: {},
    });
  }

  if (!result) {
    throw new ApiError(502, {
      code: "incomplete_stream",
      message: "The analysis ended before a result was returned. Please retry.",
      retryable: true,
      details: {},
    });
  }
  return result;
}

export async function getHealth(): Promise<HealthResponse | null> {
  try {
    const res = await fetch(`${API_BASE}/api/health`, { headers: { Accept: "application/json" } });
    if (!res.ok) return null;
    return (await res.json()) as HealthResponse;
  } catch {
    return null;
  }
}

// --------------------------------------------------------------------------- projects (owner-scoped)

export async function createProject(input: { text?: string; files?: File[]; transcriptFiles?: string[] }): Promise<ProjectState> {
  const hasFiles = Boolean(input.files && input.files.length > 0);
  if (hasFiles) {
    const form = new FormData();
    if (input.text?.trim()) form.append("text", input.text);
    for (const file of input.files || []) form.append("files", file, file.name);
    if (input.transcriptFiles?.length) form.append("transcript_kind", "transcript");
    const state = await request<ProjectState>("/api/projects", { method: "POST", body: form });
    if (state.owner_key) setOwnerKey(state.owner_key);
    return state;
  }
  const state = await request<ProjectState>("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: input.text ?? "" }),
  });
  if (state.owner_key) setOwnerKey(state.owner_key);
  return state;
}

export function listProjects(ownerKey?: string | null): Promise<{ projects: ProjectSummary[] }> {
  return request("/api/projects", {}, ownerKey);
}

export function recoverProjects(code: string): Promise<{ projects: ProjectSummary[] }> {
  return request("/api/projects/recover", { method: "POST" }, code.trim());
}

export function getProject(projectId: string, ownerKey?: string | null): Promise<ProjectState> {
  return request(`/api/projects/${encodeURIComponent(projectId)}`, {}, ownerKey);
}

export function deleteProject(projectId: string): Promise<{ deleted: boolean }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}`, { method: "DELETE" });
}

export function rotateOwnerKey(projectId: string): Promise<{ owner_key: string }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/owner-key/rotate`, { method: "POST" });
}

export function addSources(projectId: string, input: { text?: string; files?: File[] }): Promise<{ sources: SourceSummary[] }> {
  if (input.files && input.files.length > 0) {
    const form = new FormData();
    if (input.text?.trim()) form.append("text", input.text);
    for (const file of input.files) form.append("files", file, file.name);
    return request(`/api/projects/${encodeURIComponent(projectId)}/sources`, { method: "POST", body: form });
  }
  return request(`/api/projects/${encodeURIComponent(projectId)}/sources`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: input.text ?? "" }),
  });
}

export function removeSource(projectId: string, sourceId: string): Promise<{ removed: boolean }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/sources/${encodeURIComponent(sourceId)}`, { method: "DELETE" });
}

export function startAnalysis(projectId: string): Promise<{ analysis_id: string; status: string; coalesced?: boolean }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/analyses`, { method: "POST" });
}

export function createRound(
  projectId: string,
  body: { question_ids: string[]; expires_in_days?: number; context_message?: string },
): Promise<ClarificationRoundInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/rounds`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function getRound(projectId: string, roundId: string): Promise<ClarificationRoundInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/rounds/${encodeURIComponent(roundId)}`);
}

export function closeRound(projectId: string, roundId: string): Promise<ClarificationRoundInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/rounds/${encodeURIComponent(roundId)}/close`, { method: "POST" });
}

export function revokeShareToken(projectId: string, tokenId: string): Promise<ShareTokenInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/share-tokens/${encodeURIComponent(tokenId)}`, { method: "DELETE" });
}

export function rotateShareToken(projectId: string, tokenId: string): Promise<ShareTokenInfo & { share_url: string; share_path: string }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/share-tokens/${encodeURIComponent(tokenId)}/rotate`, { method: "POST" });
}

export function listBriefVersions(projectId: string): Promise<{ versions: BriefVersionInfo[] }> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/briefs`);
}

export function getBriefVersion(projectId: string, versionId: string): Promise<BriefVersionInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/briefs/${encodeURIComponent(versionId)}`);
}

export function saveBrief(
  projectId: string,
  body: { base_version_id: string; title: string; markdown: string },
): Promise<BriefVersionInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/brief`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function applyBriefVersion(projectId: string, versionId: string): Promise<BriefVersionInfo> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/briefs/${encodeURIComponent(versionId)}/apply`, { method: "POST" });
}

export function getChanges(projectId: string): Promise<{
  from_version: number | null;
  to_version: number | null;
  added: { title: string; classification: string }[];
  removed: { title: string; classification: string }[];
  changed: { title: string; from: string; to: string }[];
}> {
  return request(`/api/projects/${encodeURIComponent(projectId)}/changes`);
}

/**
 * Subscribe to the project's SSE stream using fetch (so the Authorization header works).
 * Calls `onEvent` for each event and resolves when the stream ends or is aborted.
 */
export async function streamProjectEvents(
  projectId: string,
  opts: { after?: number; signal?: AbortSignal; onEvent: (event: ProjectEvent) => void; onOpen?: () => void },
): Promise<void> {
  const after = opts.after && opts.after > 0 ? `?after=${opts.after}` : "";
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projectId)}/events${after}`, {
      headers: { Accept: "text/event-stream", ...authHeaders() },
      signal: opts.signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw networkError("Live updates could not connect.");
  }
  if (!res.ok) throw await errorFromResponse(res);
  if (!res.body) throw new ApiError(502, { code: "unexpected_response", message: "Live updates are unavailable.", retryable: true, details: {} });
  opts.onOpen?.();
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let eventName = "";
  let eventId = "";
  let dataLines: string[] = [];

  const flush = () => {
    if (dataLines.length === 0) return;
    const raw = dataLines.join("\n");
    dataLines = [];
    let parsed: ProjectEvent | null = null;
    try {
      parsed = JSON.parse(raw) as ProjectEvent;
    } catch {
      parsed = { id: Number(eventId) || 0, type: eventName || "message", project_id: projectId, round_id: null, payload: {}, created_at: "" };
    }
    if (parsed) {
      if (!parsed.id && eventId) parsed.id = Number(eventId) || 0;
      if (!parsed.type) parsed.type = eventName || "message";
      opts.onEvent(parsed);
    }
    eventName = "";
    eventId = "";
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx = buffer.indexOf("\n");
      while (idx !== -1) {
        const line = buffer.slice(0, idx).replace(/\r$/, "");
        buffer = buffer.slice(idx + 1);
        if (line === "") {
          flush();
        } else if (line.startsWith(":")) {
          // heartbeat/comment
        } else if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("id:")) {
          eventId = line.slice(3).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trimStart());
        }
        idx = buffer.indexOf("\n");
      }
    }
    flush();
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw networkError("Live updates were interrupted.");
  }
}

// --------------------------------------------------------------------------- public client endpoints (token-scoped)

export function getClientRound(token: string): Promise<ClientRoundView> {
  return request(`/api/client/${encodeURIComponent(token)}`);
}

export function submitClientAnswers(
  token: string,
  answers: { question_id: string; answer_text: string }[],
  idempotencyKey: string,
): Promise<{
  submission: { accepted_question_ids: string[]; round_id: string; round_number: number; analysis_id: string; status: string };
  round: ClientRoundView;
  created: boolean;
}> {
  return request(`/api/client/${encodeURIComponent(token)}/answers`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ answers }),
  });
}

export type { RoundQuestionInfo };
