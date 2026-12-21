import { ApiError, type AnalysisResponse, type ApiErrorDetail, type HealthResponse, type StageReport } from "../types/analysis";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export interface AnalyzeCallbacks {
  onStage?: (stage: StageReport) => void;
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
    throw new ApiError(0, {
      code: "network_error",
      message: "Could not reach the BriefReady AI service. Check your connection and try again.",
      retryable: true,
      details: {},
    });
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
