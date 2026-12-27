import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { analysisFixture, ORIGINAL_TEXT } from "./fixtures";
import * as format from "../utils/format";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

function mockHealthAndAnalyze(analyzeImpl: () => Promise<Response>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.endsWith("/api/health")) {
      return jsonResponse({
        status: "ok",
        service: "briefready-ai",
        version: "2.0.0",
        ai_configured: true,
        model: "gemini-2.5-flash",
        max_input_chars: 12000,
        rate_limit_per_minute: 10,
      });
    }
    if (url.endsWith("/api/analyze")) {
      void init;
      return analyzeImpl();
    }
    return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  localStorage.clear();
  // These tests cover the legacy stateless POST /api/analyze flow, which remains available at ?legacy=1.
  window.history.replaceState({}, "", "/?legacy=1");
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

describe("App end-to-end flow (legacy stateless mode, mocked network)", () => {
  it("shows input validation and does not call the API for an empty request", async () => {
    const fetchMock = mockHealthAndAnalyze(async () => jsonResponse(analysisFixture));
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByText(/paste a client request first/i)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/analyze"))).toBe(false);
  });

  it("loads a sample into the textarea and enables analysis", async () => {
    mockHealthAndAnalyze(async () => jsonResponse(analysisFixture));
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: /bakery website/i }));
    const box = screen.getByLabelText(/client request/i) as HTMLTextAreaElement;
    expect(box.value).toContain("small bakery in Pune");
    expect(screen.getByTestId("analyze-button")).toBeEnabled();
  });

  it("runs analyze -> workspace -> brief editor -> copy, with real highlight positions", async () => {
    const copySpy = vi.spyOn(format, "copyText").mockResolvedValue(true);
    const fetchMock = mockHealthAndAnalyze(async () => jsonResponse(analysisFixture));
    const user = userEvent.setup();
    render(<App />);

    const box = screen.getByLabelText(/client request/i);
    await user.click(box);
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));

    // Workspace appears after the result resolves
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();

    // The POST body carried the pasted text
    const analyzeCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/analyze"));
    expect(analyzeCall).toBeTruthy();
    expect(JSON.parse(String((analyzeCall![1] as RequestInit).body))).toEqual({ text: ORIGINAL_TEXT });

    // Confirmed / Needs clarification / Missing decisions are separate sections
    expect(screen.getByRole("heading", { name: "Confirmed scope" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Needs clarification" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Missing decisions" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Contradictions in the request" })).toBeInTheDocument();

    // Confirmed requirement lives in the Confirmed scope section; unclear one is not there
    const confirmedSection = screen.getByRole("heading", { name: "Confirmed scope" }).closest("section")!;
    expect(within(confirmedSection).getByText("Online menu")).toBeInTheDocument();
    expect(within(confirmedSection).queryByText("Modern design")).not.toBeInTheDocument();
    expect(within(confirmedSection).queryByText("Loyalty program")).not.toBeInTheDocument();

    // Highlight is anchored to the REAL span in the original text
    const highlight = screen.getByTestId("evidence-R1");
    expect(highlight.textContent).toBe("with an online menu");
    expect(highlight.getAttribute("data-span-start")).toBe(String(ORIGINAL_TEXT.indexOf("with an online menu")));
    // Fabricated requirement (no evidence) has no highlight
    expect(screen.queryByTestId("evidence-R4")).toBeNull();

    // Selecting the requirement marks its evidence active
    await user.click(within(confirmedSection).getByRole("button", { name: /R1\s+Online menu/i }));
    expect(screen.getByTestId("evidence-R1").getAttribute("data-active")).toBe("true");

    // Clicking the highlight selects the requirement on the right
    await user.click(screen.getByTestId("evidence-R2"));
    expect(screen.getByTestId("requirement-R2")).toHaveClass("border-teal");

    // Decision centre: questions ranked, copy questions works
    const dc = document.getElementById("decision-centre")!;
    const items = within(dc).getAllByRole("listitem");
    expect(items[0].textContent).toContain("Blocker");
    expect(items[0].textContent).toContain("Should customers complete payments");
    await user.click(screen.getByTestId("copy-questions"));
    expect(copySpy).toHaveBeenCalledWith(expect.stringContaining("Clarification questions — Bakery Website"));

    // Open brief editor, edit and copy
    await user.click(screen.getAllByRole("button", { name: /open brief editor/i })[0]);
    expect(await screen.findByRole("heading", { name: "Final brief editor" })).toBeInTheDocument();
    const editor = screen.getByLabelText(/brief markdown/i);
    await user.type(editor, "\n\n## Delivery note\nLaunch after client sign-off.");
    await user.click(screen.getAllByTestId("copy-brief")[0]);
    const copied = copySpy.mock.calls[copySpy.mock.calls.length - 1][0];
    expect(copied).toContain("## Delivery note");
    expect(copied).toContain("Launch after client sign-off.");
    expect(copied).toContain("## Confirmed requirements");
  });

  it("shows an actionable error state, preserves input, and retries successfully", async () => {
    let attempt = 0;
    mockHealthAndAnalyze(async () => {
      attempt += 1;
      if (attempt === 1) {
        return jsonResponse(
          { error: { code: "ai_rate_limited", message: "The AI service rate limit or quota was reached. Wait a moment and retry.", retryable: true, details: {} } },
          429,
        );
      }
      return jsonResponse(analysisFixture);
    });
    const user = userEvent.setup();
    render(<App />);

    const box = screen.getByLabelText(/client request/i);
    await user.click(box);
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));

    expect(await screen.findByRole("heading", { name: /AI rate limit reached/i })).toBeInTheDocument();
    // The original text is preserved in the error state
    expect(screen.getByText(ORIGINAL_TEXT)).toBeInTheDocument();

    await user.click(screen.getByTestId("retry-button"));
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    expect(attempt).toBe(2);
  });

  it("returns to the input with the text preserved when editing after an error", async () => {
    mockHealthAndAnalyze(async () =>
      jsonResponse({ error: { code: "ai_unavailable", message: "The AI service is temporarily unavailable.", retryable: true, details: {} } }, 503),
    );
    const user = userEvent.setup();
    render(<App />);
    const box = screen.getByLabelText(/client request/i);
    await user.click(box);
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByRole("heading", { name: /AI service is unavailable/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /edit request/i }));
    const boxAgain = (await screen.findByLabelText(/client request/i)) as HTMLTextAreaElement;
    expect(boxAgain.value).toBe(ORIGINAL_TEXT);
  });

  it("marks stages complete only when the backend reports them (no fake progress)", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => {
      release = r;
    });
    const encoder = new TextEncoder();
    mockHealthAndAnalyze(async () => {
      const body = new ReadableStream<Uint8Array>({
        async start(controller) {
          controller.enqueue(
            encoder.encode(
              JSON.stringify({ type: "stage", stage: { stage: "input_processing", label: "Understanding the request", status: "completed", duration_ms: 2, detail: "ok" } }) + "\n",
            ),
          );
          await gate;
          controller.enqueue(encoder.encode(JSON.stringify({ type: "result", data: analysisFixture }) + "\n"));
          controller.close();
        },
      });
      return new Response(body, { status: 200, headers: { "Content-Type": "application/x-ndjson" } });
    });
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByLabelText(/client request/i));
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));

    expect(await screen.findByText(/Analysis in progress/i)).toBeInTheDocument();
    // Only the first stage is complete while the backend is still working
    expect(await screen.findByText("Last completed step:")).toBeInTheDocument();
    expect(screen.getByText("Last completed step:").textContent).toContain("Understanding the request");
    // Stage 2 is still pending -> not marked complete
    expect(screen.queryByText("4 candidate requirements")).toBeNull();

    release();
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
  });
});
