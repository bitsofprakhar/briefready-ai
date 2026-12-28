import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { analysisFixture, ORIGINAL_TEXT } from "./fixtures";
import { SAMPLE_REQUESTS } from "../utils/samples";
import type { ClientRoundView, ProjectState } from "../types/analysis";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

const OWNER_KEY = "owner-key-test-1234567890";

function projectState(overrides: Partial<ProjectState> = {}): ProjectState {
  const analysis = { ...analysisFixture, sources: [{ id: "src1", kind: "text", label: "Client request", text: ORIGINAL_TEXT }] };
  return {
    project: {
      id: "proj1",
      title: "Bakery Website",
      project_type: "business_website",
      version: 2,
      current_analysis_id: "an1",
      current_brief_version_id: "bv1",
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    },
    analysis_id: "an1",
    analysis_status: "completed",
    analysis_version: 1,
    analysis_error: null,
    analysis,
    sources: [{ id: "src1", kind: "text", label: "Client request", char_count: ORIGINAL_TEXT.length, status: "active" }],
    questions: [
      {
        id: "q1",
        question_key: "k1",
        priority: "blocker",
        kind: "contradiction",
        question: "Should customers complete payments through the website, or only submit orders (e.g. via WhatsApp) and pay outside the website?",
        why_it_matters: "The two statements conflict.",
        related_requirement_ids: ["R4"],
        related_decision_key: "",
        source_quotes: [],
        status: "pending",
        round_id: "",
        round_number: null,
        resolution_summary: "",
        answer_text: "",
      },
    ],
    rounds: [],
    brief_versions: [
      {
        id: "bv1",
        version_number: 1,
        title: "Bakery Website",
        source: "generated",
        status: "current",
        parent_version_id: null,
        base_version_id: null,
        content_hash: "h",
        created_at: new Date().toISOString(),
        analysis_id: "an1",
        markdown: analysisFixture.brief.markdown,
      },
    ],
    current_brief: {
      id: "bv1",
      version_number: 1,
      title: "Bakery Website",
      source: "generated",
      status: "current",
      parent_version_id: null,
      base_version_id: null,
      content_hash: "h",
      created_at: new Date().toISOString(),
      analysis_id: "an1",
      markdown: analysisFixture.brief.markdown,
    },
    pending_brief: null,
    share_tokens: [],
    ...overrides,
  };
}

function clientRound(overrides: Partial<ClientRoundView> = {}): ClientRoundView {
  return {
    project_title: "Bakery Website",
    round_number: 1,
    status: "open",
    context_message: "Please confirm these details.",
    expires_at: new Date(Date.now() + 7 * 86400000).toISOString(),
    questions: [
      {
        question_id: "q1",
        status: "shared",
        priority: "blocker",
        kind: "contradiction",
        question: "Should customers complete payments through the website, or only submit orders and pay outside the website?",
        why_it_matters: "The two statements conflict.",
        context_quotes: ["I want online payments also, but customers should not be able to pay through the website."],
        answer_text: "",
        resolution_summary: "",
      },
    ],
    progress: { answered: 0, total: 1 },
    ...overrides,
  };
}

/** A fetch mock that streams a single SSE batch and then closes (so the hook reconnects in the background). */
function sseResponse(events: unknown[] = []) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode(": connected\n\n"));
      for (const ev of events) {
        const e = ev as { id: number; type: string };
        controller.enqueue(encoder.encode(`id: ${e.id}\nevent: ${e.type}\ndata: ${JSON.stringify(ev)}\n\n`));
      }
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

interface MockOptions {
  project?: ProjectState;
  client?: ClientRoundView;
  clientError?: { status: number; code: string; message: string };
  sseEvents?: unknown[];
  onCreate?: (body: unknown) => void;
  onSubmitAnswers?: (body: unknown, idem: string | null) => void;
}

function mockApi(opts: MockOptions = {}) {
  const project = opts.project ?? projectState();
  let sseCalls = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method || "GET").toUpperCase();
    if (url.endsWith("/api/health")) {
      return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "gemini-2.5-flash", max_input_chars: 12000, rate_limit_per_minute: 10 });
    }
    if (url.endsWith("/api/projects") && method === "POST") {
      opts.onCreate?.(JSON.parse(String(init?.body || "{}")));
      return jsonResponse({ ...project, owner_key: OWNER_KEY });
    }
    if (url.endsWith("/api/projects") && method === "GET") {
      return jsonResponse({ projects: [] });
    }
    if (url.includes("/api/projects/proj1/events")) {
      sseCalls += 1;
      return sseResponse(sseCalls === 1 ? opts.sseEvents ?? [] : []);
    }
    if (url.endsWith("/api/projects/proj1") && method === "GET") {
      return jsonResponse(project);
    }
    if (url.endsWith("/api/projects/proj1/rounds") && method === "POST") {
      return jsonResponse(
        {
          id: "round1",
          round_number: 1,
          status: "open",
          context_message: "Please confirm these details.",
          created_at: new Date().toISOString(),
          closed_at: null,
          questions: [
            {
              id: "rq1",
              round_id: "round1",
              question_id: "q1",
              status: "shared",
              priority: "blocker",
              kind: "contradiction",
              question: project.questions[0].question,
              why_it_matters: "The two statements conflict.",
              related_requirement_ids: ["R4"],
              related_decision_key: "",
              source_quotes: [],
              resolution_summary: "",
              resolved_at: null,
              updated_at: new Date().toISOString(),
              answer_text: "",
              answered_at: null,
            },
          ],
          share_tokens: [],
          share_url: "http://localhost/c/secret-token-abc",
          share_path: "/c/secret-token-abc",
          token: "secret-token-abc",
        },
        201,
      );
    }
    if (url.endsWith("/api/projects/proj1/changes")) {
      return jsonResponse({ from_version: null, to_version: 1, added: [], removed: [], changed: [] });
    }
    if (url.endsWith("/api/client/secret-token-abc") && method === "GET") {
      if (opts.clientError) {
        return jsonResponse({ error: { code: opts.clientError.code, message: opts.clientError.message, retryable: false, details: {} } }, opts.clientError.status);
      }
      return jsonResponse(opts.client ?? clientRound());
    }
    if (url.endsWith("/api/client/secret-token-abc/answers") && method === "POST") {
      opts.onSubmitAnswers?.(JSON.parse(String(init?.body || "{}")), (init?.headers as Record<string, string> | undefined)?.["Idempotency-Key"] ?? null);
      const submitted = clientRound();
      submitted.questions[0].answer_text = "Only submit orders and pay outside the website.";
      submitted.questions[0].status = "answered";
      submitted.progress = { answered: 1, total: 1 };
      return jsonResponse(
        {
          submission: { accepted_question_ids: ["q1"], round_id: "round1", round_number: 1, analysis_id: "an2", status: "accepted" },
          round: submitted,
          created: true,
        },
        202,
      );
    }
    return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState({}, "", "/");
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

describe("Persistent project flow (mocked network)", () => {
  it("home creates a project from pasted text and opens the project workspace with highlights", async () => {
    let createdBody: unknown = null;
    const fetchMock = mockApi({ onCreate: (b) => (createdBody = b) });
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByLabelText(/client request/i));
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));

    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    expect(createdBody).toEqual({ text: ORIGINAL_TEXT });
    // The owner key returned once is stored for later requests.
    expect(localStorage.getItem("briefready.owner_key")).toBe(OWNER_KEY);
    // Highlight anchored to the real span in the source text.
    const highlight = screen.getByTestId("evidence-R1");
    expect(highlight.textContent).toBe("with an online menu");
    expect(highlight.getAttribute("data-span-start")).toBe(String(ORIGINAL_TEXT.indexOf("with an online menu")));
    // Owner header shows analysis version + live connection state.
    expect(screen.getByTestId("analysis-version").textContent).toContain("v1");
    // The project is routed at /projects/proj1.
    expect(window.location.pathname).toBe("/projects/proj1");
    // SSE stream was opened with the owner key.
    const sseCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/api/projects/proj1/events"));
    expect(sseCall).toBeTruthy();
    expect((sseCall![1] as RequestInit).headers).toMatchObject({ Authorization: `Bearer ${OWNER_KEY}` });
  });

  it("creating another project from the same browser reuses the stored owner key", async () => {
    // Regression: the backend allows one owner key to own many projects. The browser must keep
    // sending its stored key on create so the new project lands in the same project list.
    localStorage.setItem("briefready.owner_key", OWNER_KEY);
    const fetchMock = mockApi();
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByLabelText(/client request/i));
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    const createCall = fetchMock.mock.calls.find(([u, init]) => String(u).endsWith("/api/projects") && ((init as RequestInit | undefined)?.method || "").toUpperCase() === "POST");
    expect(createCall).toBeTruthy();
    expect((createCall![1] as RequestInit).headers).toMatchObject({ Authorization: `Bearer ${OWNER_KEY}` });
    expect(localStorage.getItem("briefready.owner_key")).toBe(OWNER_KEY);
  });

  it("home page does not claim that nothing is stored (projects are persistent)", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByTestId("privacy-chip")).toHaveTextContent(/saved to your private project/i);
    expect(screen.queryByText(/nothing is stored on our servers/i)).toBeNull();
    expect(screen.getByText(/analyses are saved as projects/i)).toBeInTheDocument();
  });

  it("loads every sample request on the first click even after the textarea was focused, without submitting", async () => {
    const fetchMock = mockApi();
    const user = userEvent.setup();
    render(<App />);
    const box = (await screen.findByLabelText(/client request/i)) as HTMLTextAreaElement;

    for (const sample of SAMPLE_REQUESTS) {
      // Focus the empty textarea first: the previous blur-triggered validation shifted the
      // layout between mousedown and mouseup and swallowed the first click on a sample.
      await user.click(box);
      await user.click(screen.getByTestId(`sample-${sample.id}`));
      expect(box.value).toBe(sample.text);
      expect(screen.queryByText(/paste a client request first/i)).toBeNull();
      expect(screen.queryByText(/that is too short to analyse/i)).toBeNull();
    }

    // Selecting a sample never creates a project or starts an analysis.
    const submitted = fetchMock.mock.calls.some(([u, init]) => {
      const method = ((init as RequestInit | undefined)?.method || "GET").toUpperCase();
      return String(u).endsWith("/api/projects") && method === "POST";
    });
    expect(submitted).toBe(false);
  });

  it("shows the empty-input error only after submission and clears it when a sample is selected", async () => {
    mockApi();
    const user = userEvent.setup();
    render(<App />);
    const box = (await screen.findByLabelText(/client request/i)) as HTMLTextAreaElement;

    // Focusing and leaving an empty box must not show an empty-input error.
    await user.click(box);
    await user.tab();
    expect(screen.queryByText(/paste a client request first/i)).toBeNull();

    // A genuine submission attempt still validates the empty input.
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByText(/paste a client request first/i)).toBeInTheDocument();

    // Selecting a sample loads valid content and clears the stale validation error.
    await user.click(screen.getByTestId("sample-bakery"));
    expect(box.value).toBe(SAMPLE_REQUESTS[0].text);
    expect(screen.queryByText(/paste a client request first/i)).toBeNull();
  });

  it("selects questions by default, creates a share link and shows it once", async () => {
    const fetchMock = mockApi();
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByLabelText(/client request/i));
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();

    // The blocker question is pre-selected for sharing.
    expect(screen.getByTestId("selected-question-count").textContent).toContain("1 selected");
    await user.click(screen.getByTestId("share-with-client"));
    expect(await screen.findByTestId("created-link")).toBeInTheDocument();
    expect(screen.getByTestId("share-link-url").textContent).toBe("http://localhost/c/secret-token-abc");
    const roundCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/projects/proj1/rounds"));
    expect(JSON.parse(String((roundCall![1] as RequestInit).body))).toMatchObject({ question_ids: ["q1"], expires_in_days: 7 });
  });

  it("a live analysis_completed event refreshes the project without a page reload", async () => {
    const initial = projectState({ analysis_version: 1 });
    const updated = projectState({
      analysis_version: 2,
      questions: [{ ...projectState().questions[0], status: "resolved", round_id: "round1", round_number: 1, answer_text: "Only submit orders and pay outside.", resolution_summary: "The client's answer resolves this conflict." }],
    });
    let projectCalls = 0;
    const events = [
      { id: 1, type: "answer_received", project_id: "proj1", round_id: "round1", payload: {}, created_at: "" },
      { id: 2, type: "analysis_completed", project_id: "proj1", round_id: null, payload: { version: 2 }, created_at: "" },
    ];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/health")) return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "m", max_input_chars: 12000, rate_limit_per_minute: 10 });
      if (url.endsWith("/api/projects") && method === "GET") return jsonResponse({ projects: [] });
      if (url.endsWith("/api/projects") && method === "POST") return jsonResponse({ ...initial, owner_key: OWNER_KEY });
      if (url.endsWith("/api/projects/proj1/events")) {
        // First connection: stream events after a short delay; subsequent connections stay empty.
        if (projectCalls >= 2) return sseResponse(events);
        return sseResponse([]);
      }
      if (url.endsWith("/api/projects/proj1")) {
        projectCalls += 1;
        return jsonResponse(projectCalls >= 3 ? updated : initial);
      }
      if (url.endsWith("/api/projects/proj1/changes")) return jsonResponse({ from_version: 1, to_version: 2, added: [], removed: [], changed: [] });
      return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByLabelText(/client request/i));
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    // After the reconnecting stream delivers analysis_completed, the project refetches and shows v2.
    expect(await screen.findByText("Analysis v2")).toBeInTheDocument();
  });

  it("reload on a project URL recovers state from the server (refresh recovery)", async () => {
    localStorage.setItem("briefready.owner_key", OWNER_KEY);
    mockApi();
    window.history.replaceState({}, "", "/projects/proj1");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Confirmed scope" })).toBeInTheDocument();
    expect(screen.getByTestId("evidence-R1").textContent).toBe("with an online menu");
  });

  it("legacy stateless responses without a sources list still highlight spans that carry a source_id", async () => {
    // Regression: the multi-source pipeline tags spans with source_id="src_0"; a single-source
    // legacy response has no `sources` array, so those spans must still map to the original request.
    window.history.replaceState({}, "", "/?legacy=1");
    const legacy = JSON.parse(JSON.stringify(analysisFixture));
    const start = ORIGINAL_TEXT.indexOf("with an online menu");
    legacy.confirmed_requirements[0].evidence = [{ start, end: start + "with an online menu".length, text: "with an online menu", source_id: "src_0" }];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/health")) return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "m", max_input_chars: 12000, rate_limit_per_minute: 10 });
      if (url.endsWith("/api/analyze")) return jsonResponse(legacy);
      return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByLabelText(/client request/i));
    await user.paste(ORIGINAL_TEXT);
    await user.click(screen.getByTestId("analyze-button"));
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    const highlight = screen.getByTestId("evidence-R1");
    expect(highlight.textContent).toBe("with an online menu");
    expect(highlight.getAttribute("data-span-start")).toBe(String(start));
  });

  it("shows a clear not-found state when the owner key is missing on a project URL", async () => {
    mockApi();
    window.history.replaceState({}, "", "/projects/proj1");
    const fetchMock = vi.fn(async () => jsonResponse({ error: { code: "owner_key_required", message: "A project owner key is required.", retryable: false, details: {} } }, 401));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    expect(await screen.findByText(/Project access key needed/i)).toBeInTheDocument();
    expect(screen.getByTestId("recovery-input")).toBeInTheDocument();
  });

  it("brief editor saves a new version with the base version id and shows version history", async () => {
    localStorage.setItem("briefready.owner_key", OWNER_KEY);
    const fetchMock = mockApi();
    window.history.replaceState({}, "", "/projects/proj1/brief");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Final brief editor" })).toBeInTheDocument();
    expect(screen.getByTestId("brief-version-history")).toBeInTheDocument();
    const editor = screen.getByLabelText(/brief markdown/i);
    await user.type(editor, "\n\n## Note\nAdded by freelancer.");
    await user.click(screen.getByTestId("save-brief-version"));
    const patchCall = fetchMock.mock.calls.find(([, init]) => ((init as RequestInit | undefined)?.method || "").toUpperCase() === "PATCH");
    expect(patchCall).toBeTruthy();
    const body = JSON.parse(String((patchCall![1] as RequestInit).body));
    expect(body.base_version_id).toBe("bv1");
    expect(body.markdown).toContain("Added by freelancer.");
  });

  it("shows a pending regenerated brief and applies it", async () => {
    localStorage.setItem("briefready.owner_key", OWNER_KEY);
    const base = projectState();
    const pending = {
      ...base.brief_versions[0],
      id: "bv2",
      version_number: 2,
      source: "regenerated",
      status: "pending_review",
      markdown: "# Bakery Website\n\n## Confirmed requirements\n- Regenerated content\n",
    };
    mockApi({ project: projectState({ pending_brief: pending }) });
    window.history.replaceState({}, "", "/projects/proj1/brief");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByTestId("pending-brief-banner")).toBeInTheDocument();
    await user.click(screen.getByTestId("apply-regenerated-brief"));
    expect(vi.mocked(fetch).mock.calls.some(([u]) => String(u).endsWith("/api/projects/proj1/briefs/bv2/apply"))).toBe(true);
  });
});

describe("Client clarification page (mocked network)", () => {
  it("shows shared questions, progress and submits partial answers with an idempotency key", async () => {
    let submittedBody: unknown = null;
    let idemKey: string | null = null;
    mockApi({ onSubmitAnswers: (b, k) => ((submittedBody = b), (idemKey = k)) });
    window.history.replaceState({}, "", "/c/secret-token-abc");
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    expect(screen.getByText(/Clarification questions · Round 1/)).toBeInTheDocument();
    expect(screen.getByText("Please confirm these details.")).toBeInTheDocument();
    expect(screen.getByTestId("client-progress").textContent).toContain("0 of 1 answered");
    // Submitting with no answer is disabled.
    expect(screen.getByTestId("client-submit")).toBeDisabled();

    await user.type(screen.getByTestId("client-answer-1"), "Only submit orders and pay outside the website.");
    expect(screen.getByTestId("client-progress").textContent).toContain("1 of 1 answered");
    expect(screen.getByTestId("client-submit")).toBeEnabled();
    await user.click(screen.getByTestId("client-submit"));

    expect(await screen.findByTestId("client-submitted")).toBeInTheDocument();
    expect(submittedBody).toEqual({ answers: [{ question_id: "q1", answer_text: "Only submit orders and pay outside the website." }] });
    expect(idemKey).toBeTruthy();
    // No owner chrome or owner key is exposed on the client page.
    expect(localStorage.getItem("briefready.owner_key")).toBeNull();
    expect(screen.queryByTestId("recovery-panel")).toBeNull();
  });

  it("shows a clear expired-link state", async () => {
    mockApi({ clientError: { status: 410, code: "link_expired", message: "This clarification link has expired." } });
    window.history.replaceState({}, "", "/c/secret-token-abc");
    render(<App />);
    expect(await screen.findByTestId("client-error-link_expired")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "This link has expired" })).toBeInTheDocument();
  });

  it("shows a clear revoked-link state", async () => {
    mockApi({ clientError: { status: 410, code: "link_revoked", message: "This clarification link has been revoked." } });
    window.history.replaceState({}, "", "/c/secret-token-abc");
    render(<App />);
    expect(await screen.findByTestId("client-error-link_revoked")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "This link has been withdrawn" })).toBeInTheDocument();
  });

  it("shows an invalid-link state for an unknown token", async () => {
    mockApi({ clientError: { status: 404, code: "link_invalid", message: "This clarification link is not valid." } });
    window.history.replaceState({}, "", "/c/secret-token-abc");
    render(<App />);
    expect(await screen.findByTestId("client-error-link_invalid")).toBeInTheDocument();
  });
});

describe("Project page recovery code", () => {
  it("shows the recovery code and the sources manager", async () => {
    localStorage.setItem("briefready.owner_key", OWNER_KEY);
    mockApi();
    window.history.replaceState({}, "", "/projects/proj1");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    await user.click(screen.getByTestId("toggle-recovery-code"));
    expect(screen.getByTestId("recovery-code").textContent).toBe(OWNER_KEY);
    expect(screen.getByTestId("sources-manager")).toBeInTheDocument();
    expect(within(screen.getByTestId("sources-list")).getByText("Client request")).toBeInTheDocument();
  });
});
