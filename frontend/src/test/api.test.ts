import { afterEach, describe, expect, it, vi } from "vitest";
import { analyzeRequest } from "../services/api";
import { ApiError, type StageReport } from "../types/analysis";
import { analysisFixture } from "./fixtures";

function streamResponse(lines: string[], init: ResponseInit = {}) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const line of lines) controller.enqueue(encoder.encode(line));
      controller.close();
    },
  });
  return new Response(body, {
    status: 200,
    headers: { "Content-Type": "application/x-ndjson" },
    ...init,
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("analyzeRequest (NDJSON stream)", () => {
  it("emits stage callbacks in backend order and resolves with the result", async () => {
    const stage: StageReport = { stage: "input_processing", label: "Understanding the request", status: "completed", duration_ms: 2, detail: "ok" };
    const lines = [
      JSON.stringify({ type: "stage", stage }) + "\n",
      JSON.stringify({ type: "stage", stage: { ...stage, stage: "ai_extraction", label: "Extracting requirements" } }) + "\n",
      JSON.stringify({ type: "result", data: analysisFixture }) + "\n",
    ];
    // Split a line across chunks to verify buffering
    const encoder = new TextEncoder();
    const first = encoder.encode(lines[0].slice(0, 10));
    const rest = encoder.encode(lines[0].slice(10) + lines[1] + lines[2]);
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(first);
        c.enqueue(rest);
        c.close();
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(body, { status: 200, headers: { "Content-Type": "application/x-ndjson" } })),
    );

    const stages: string[] = [];
    const result = await analyzeRequest("some text", { onStage: (s) => stages.push(s.stage) });
    expect(stages).toEqual(["input_processing", "ai_extraction"]);
    expect(result.request_id).toBe(analysisFixture.request_id);
  });

  it("throws ApiError from an error event", async () => {
    const lines = [
      JSON.stringify({ type: "stage", stage: { stage: "input_processing", label: "x", status: "completed", duration_ms: 1, detail: "" } }) + "\n",
      JSON.stringify({ type: "error", error: { code: "ai_rate_limited", message: "Rate limit reached.", retryable: true, details: {} } }) + "\n",
    ];
    vi.stubGlobal("fetch", vi.fn(async () => streamResponse(lines)));
    const stages: string[] = [];
    await expect(analyzeRequest("x", { onStage: (s) => stages.push(s.stage) })).rejects.toMatchObject({
      name: "ApiError",
      code: "ai_rate_limited",
      retryable: true,
    });
    // Only the stage that truly completed was reported
    expect(stages).toEqual(["input_processing"]);
  });

  it("falls back to plain JSON when the server does not stream", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(analysisFixture), { status: 200, headers: { "Content-Type": "application/json" } })),
    );
    const result = await analyzeRequest("x");
    expect(result.project.title).toBe("Bakery Website");
  });

  it("maps structured HTTP errors (422 invalid input) to ApiError", async () => {
    const body = { error: { code: "invalid_input", message: "Paste a client request before analysing.", retryable: false, details: { min_chars: 20 } } };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 422, headers: { "Content-Type": "application/json" } })));
    await expect(analyzeRequest("hi")).rejects.toMatchObject({ status: 422, code: "invalid_input", retryable: false });
  });

  it("maps 429 with Retry-After header", async () => {
    const body = { error: { code: "rate_limited", message: "Too many analyses.", retryable: true, details: {} } };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(body), { status: 429, headers: { "Content-Type": "application/json", "Retry-After": "42" } })),
    );
    try {
      await analyzeRequest("hello world this is a request");
      expect.unreachable("should throw");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect((err as ApiError).retryAfter).toBe(42);
      expect((err as ApiError).code).toBe("rate_limited");
    }
  });

  it("maps network failures to a retryable network_error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(analyzeRequest("x")).rejects.toMatchObject({ code: "network_error", retryable: true });
  });

  it("errors when the stream ends without a result", async () => {
    const lines = [JSON.stringify({ type: "stage", stage: { stage: "input_processing", label: "x", status: "completed", duration_ms: 1, detail: "" } }) + "\n"];
    vi.stubGlobal("fetch", vi.fn(async () => streamResponse(lines)));
    await expect(analyzeRequest("x")).rejects.toMatchObject({ code: "incomplete_stream" });
  });
});
