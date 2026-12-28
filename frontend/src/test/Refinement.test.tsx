import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { analysisFixture, ORIGINAL_TEXT } from "./fixtures";
import { computeWorkflow } from "../utils/workflow";
import type { ClientRoundView, ProjectState, RequirementV3 } from "../types/analysis";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

const OWNER_KEY = "owner-key-test-1234567890";

function baseState(overrides: Partial<ProjectState> = {}): ProjectState {
  const analysis = { ...analysisFixture, sources: [{ id: "src1", kind: "text", label: "Client request", text: ORIGINAL_TEXT }] };
  return {
    project: { id: "proj1", title: "Bakery Website", project_type: "business_website", version: 2, current_analysis_id: "an1", current_brief_version_id: "bv1", created_at: new Date().toISOString(), updated_at: new Date().toISOString() },
    analysis_id: "an1",
    analysis_status: "completed",
    analysis_version: 1,
    analysis_error: null,
    analysis,
    sources: [{ id: "src1", kind: "text", label: "Client request", char_count: ORIGINAL_TEXT.length, status: "active" }],
    questions: [
      { id: "q1", question_key: "k1", priority: "blocker", kind: "contradiction", question: "Should customers complete payments through the website, or only submit orders (e.g. via WhatsApp) and pay outside the website?", why_it_matters: "The two statements conflict.", related_requirement_ids: ["R4"], related_decision_key: "", source_quotes: [], status: "pending", round_id: "", round_number: null, resolution_summary: "", answer_text: "" },
      { id: "q2", question_key: "k2", priority: "high", kind: "missing_decision", question: "Which pages should the website include?", why_it_matters: "Pages decide effort.", related_requirement_ids: [], related_decision_key: "pages_structure", source_quotes: [], status: "pending", round_id: "", round_number: null, resolution_summary: "", answer_text: "" },
      { id: "q3", question_key: "k3", priority: "medium", kind: "unclear_requirement", question: "What does 'modern' mean for this brand?", why_it_matters: "Design direction.", related_requirement_ids: ["R3"], related_decision_key: "", source_quotes: [], status: "pending", round_id: "", round_number: null, resolution_summary: "", answer_text: "" },
    ],
    rounds: [],
    brief_versions: [{ id: "bv1", version_number: 1, title: "Bakery Website", source: "generated", status: "current", parent_version_id: null, base_version_id: null, content_hash: "h", created_at: new Date().toISOString(), analysis_id: "an1", markdown: analysisFixture.brief.markdown }],
    current_brief: { id: "bv1", version_number: 1, title: "Bakery Website", source: "generated", status: "current", parent_version_id: null, base_version_id: null, content_hash: "h", created_at: new Date().toISOString(), analysis_id: "an1", markdown: analysisFixture.brief.markdown },
    pending_brief: null,
    share_tokens: [],
    ...overrides,
  };
}

function sseEmpty() {
  const body = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(new TextEncoder().encode(": connected\n\n")); c.close(); } });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

function mockProject(project: ProjectState, opts: { client?: ClientRoundView } = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method || "GET").toUpperCase();
    if (url.endsWith("/api/health")) return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "m", max_input_chars: 12000, rate_limit_per_minute: 10 });
    if (url.endsWith("/api/projects") && method === "GET") return jsonResponse({ projects: [] });
    if (url.endsWith("/api/projects") && method === "POST") return jsonResponse({ ...project, owner_key: OWNER_KEY });
    if (url.includes("/api/projects/proj1/events")) return sseEmpty();
    if (url.endsWith("/api/projects/proj1") && method === "GET") return jsonResponse(project);
    if (url.endsWith("/api/projects/proj1/changes")) return jsonResponse({ from_version: 1, to_version: 1, added: [], removed: [], changed: [] });
    if (url.endsWith("/api/projects/proj1/sources") && method === "POST") {
      const body = JSON.parse(String(init?.body || "{}")) as { text?: string };
      const newSource: ProjectState["sources"][number] = {
        id: "src2",
        kind: "text",
        label: "Pasted text",
        char_count: body.text?.length ?? 0,
        status: "active",
      };
      project.sources = [...project.sources, newSource];
      return jsonResponse(newSource, 201);
    }
    if (url.includes("/api/projects/proj1/sources/") && method === "DELETE") {
      const sourceId = url.split("/sources/")[1];
      project.sources = project.sources.filter((s) => s.id !== sourceId);
      return jsonResponse({ removed: true });
    }
    if (url.endsWith("/api/projects/proj1/briefs/bv2") && method === "GET") {
      return jsonResponse({ ...project.pending_brief, markdown: "# Bakery Website\n\n## Confirmed requirements\n- Menu display — verified from the client answer\n- Order submission without onsite payment\n" });
    }
    if (url.endsWith("/api/client/tok") && method === "GET") return jsonResponse(opts.client);
    return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("briefready.owner_key", OWNER_KEY);
  window.history.replaceState({}, "", "/");
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

describe("Workflow indicator (derived only from project state)", () => {
  it("analyse is current when no question has been shared yet", () => {
    const wf = computeWorkflow(baseState(), "analysis");
    expect(wf.current).toBe("clarify");
    expect(wf.steps.find((s) => s.key === "analyse")?.state).toBe("done");
    expect(wf.steps.find((s) => s.key === "clarify")?.state).toBe("current");
  });

  it("shows resolve as current while questions are with the client", () => {
    const base = baseState();
    const state = baseState({
      // Real state: the shared question's status is "shared"; the others are still pending.
      questions: base.questions.map((q) => (q.id === "q1" ? { ...q, status: "shared", round_id: "r1", round_number: 1 } : q)),
      rounds: [{ id: "r1", round_number: 1, status: "open", context_message: "", created_at: new Date().toISOString(), closed_at: null, questions: [{ id: "rq1", round_id: "r1", question_id: "q1", status: "shared", priority: "blocker", kind: "contradiction", question: "Q", why_it_matters: "", related_requirement_ids: [], related_decision_key: "", source_quotes: [], resolution_summary: "", resolved_at: null, updated_at: new Date().toISOString(), answer_text: "", answered_at: null }], share_tokens: [] }],
    });
    const wf = computeWorkflow(state, "analysis");
    expect(wf.current).toBe("resolve");
    expect(wf.steps.find((s) => s.key === "resolve")?.state).toBe("current");
    expect(wf.steps.find((s) => s.key === "resolve")?.hint).toMatch(/awaiting the client/);
    // Viewing the brief must not mark Resolve as done.
    const briefView = computeWorkflow(state, "brief");
    expect(briefView.current).toBe("resolve");
    expect(briefView.viewing).toBe("finalize");
    expect(briefView.steps.find((s) => s.key === "resolve")?.state).toBe("current");
  });

  it("reaches finalize only when every question is resolved and no issues remain", () => {
    const resolved = baseState({
      questions: [],
      analysis: { ...baseState().analysis!, contradictions: [], unclear_requirements: [] },
    });
    const wf = computeWorkflow(resolved, "analysis");
    expect(wf.current).toBe("finalize");
    expect(wf.steps.find((s) => s.key === "finalize")?.state).toBe("current");
  });

  it("renders the workflow bar on the project page with a next action", async () => {
    mockProject(baseState());
    window.history.replaceState({}, "", "/projects/proj1");
    render(<App />);
    expect(await screen.findByTestId("workflow-bar")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-bar").getAttribute("data-current-step")).toBe("clarify");
    expect(screen.getByTestId("next-action")).toHaveTextContent(/3 questions ready to send/);
  });
});

describe("Project page: question preselection (regression)", () => {
  it("preselects blocker and high questions even when the project is opened before questions arrive", async () => {
    // First load: analysis still running (no questions yet); then completed with questions.
    const running = baseState({ analysis_status: "running", questions: [], analysis: null });
    const done = baseState();
    let calls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/health")) return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "m", max_input_chars: 12000, rate_limit_per_minute: 10 });
      if (url.includes("/api/projects/proj1/events")) return sseEmpty();
      if (url.endsWith("/api/projects/proj1") && method === "GET") {
        calls += 1;
        return jsonResponse(calls <= 2 ? running : done);
      }
      return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    window.history.replaceState({}, "", "/projects/proj1");
    const user = userEvent.setup();
    render(<App />);
    // Wait until the completed state is rendered (SSE reconnect triggers a refetch).
    expect(await screen.findByTestId("share-panel", {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getByTestId("selected-question-count")).toHaveTextContent("2 selected");
    expect(screen.getByTestId("share-with-client")).toBeEnabled();
    void user;
  });
});

describe("Requirement card: evidence support vs clarity", () => {
  it("shows support and clarity as separate verdicts; vague wording is a clarity issue", async () => {
    const req: RequirementV3 = {
      ...analysisFixture.unclear_requirements[0],
      id: "R3",
      title: "Modern design",
      review_flags: ["vague_wording", "semantic_uncertain"],
      ambiguity_terms: ["modern"],
      semantic_checks: [
        { check_id: "R3", claim: "Modern design", evidence_quote: "a modern website", source_id: "", relation: "uncertain", confidence: 0.45, optional: false, explanation: "The quote is a vague statement.", method: "rules" },
        { check_id: "R3", claim: "Modern design", evidence_quote: "a modern website", source_id: "", relation: "entails", confidence: 0.9, optional: false, explanation: "The quote asks for a modern website.", method: "ai" },
      ],
    };
    const state = baseState({
      analysis: { ...baseState().analysis!, unclear_requirements: [req], confirmed_requirements: [baseState().analysis!.confirmed_requirements[0]] },
      questions: [],
    });
    mockProject(state);
    window.history.replaceState({}, "", "/projects/proj1");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByTestId("requirement-R3")).toBeInTheDocument();
    const verdict = screen.getByTestId("verdict-R3");
    expect(verdict).toHaveTextContent(/Support/);
    expect(verdict).toHaveTextContent(/Supported by evidence/);
    expect(verdict).toHaveTextContent(/Clarity/);
    expect(verdict).toHaveTextContent(/Vague wording/);
    // Expand details: the two concepts are explained.
    const btn = within(screen.getByTestId("requirement-R3")).getByRole("button", { name: /why this classification/i });
    await user.click(btn);
    expect(screen.getByTestId("semantic-R3")).toHaveTextContent(/support/i);
    expect(screen.getByTestId("semantic-R3")).toHaveTextContent(/clarity/i);
  });
});

describe("Brief editor: regenerated brief review", () => {
  it("summarises what the pending regenerated brief changes and protects the manual edit", async () => {
    const pending = { ...baseState().brief_versions[0], id: "bv2", version_number: 2, source: "regenerated", status: "pending_review", markdown: undefined };
    mockProject(baseState({ pending_brief: pending }));
    window.history.replaceState({}, "", "/projects/proj1/brief");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByTestId("pending-brief-banner")).toBeInTheDocument();
    expect(await screen.findByTestId("pending-brief-diff")).toBeInTheDocument();
    expect(screen.getByTestId("pending-brief-diff")).toHaveTextContent(/Order submission without onsite payment/);
    expect(screen.getByTestId("apply-regenerated-brief")).toBeInTheDocument();
    void user;
  });

  it("shows the workflow bar on the brief page", async () => {
    mockProject(baseState());
    window.history.replaceState({}, "", "/projects/proj1/brief");
    render(<App />);
    expect(await screen.findByTestId("workflow-bar")).toBeInTheDocument();
    expect(screen.getByTestId("brief-version-history")).toBeInTheDocument();
  });
});

describe("Client page refinements", () => {
  const client: ClientRoundView = {
    project_title: "Bakery Website",
    round_number: 1,
    status: "open",
    context_message: "Please confirm these details.",
    expires_at: new Date(Date.now() + 7 * 86400000).toISOString(),
    questions: [
      { question_id: "q1", status: "shared", priority: "blocker", kind: "contradiction", question: "Should customers complete payments through the website?", why_it_matters: "The two statements conflict.", context_quotes: ["I want online payments also"], answer_text: "", resolution_summary: "" },
      { question_id: "q2", status: "shared", priority: "high", kind: "missing_decision", question: "Which pages should the website include?", why_it_matters: "Pages decide effort.", context_quotes: [], answer_text: "", resolution_summary: "" },
    ],
    progress: { answered: 0, total: 2 },
  };

  it("explains why the client is asked, marks answered questions and enables partial submission", async () => {
    mockProject(baseState(), { client });
    window.history.replaceState({}, "", "/c/tok");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    expect(screen.getByText(/Your freelancer has a few questions/i)).toBeInTheDocument();
    expect(screen.getByTestId("client-progress")).toHaveTextContent("0 of 2 answered");
    expect(screen.getByTestId("client-submit")).toBeDisabled();
    await user.type(screen.getByTestId("client-answer-1"), "Only submit orders and pay outside the website.");
    expect(screen.getByTestId("client-progress")).toHaveTextContent("1 of 2 answered");
    expect(within(screen.getByTestId("client-question-1")).getByText("Answered")).toBeInTheDocument();
    expect(screen.getByTestId("client-submit")).toBeEnabled();
  });

  it("shows a helpful expired-link state with a next step", async () => {
    const fetchMock = vi.fn(async () => jsonResponse({ error: { code: "link_expired", message: "expired", retryable: false, details: {} } }, 410));
    vi.stubGlobal("fetch", fetchMock);
    window.history.replaceState({}, "", "/c/tok");
    render(<App />);
    const el = await screen.findByTestId("client-error-link_expired");
    expect(el).toHaveTextContent(/Ask the person who sent it to share a new link/i);
  });
});

describe("Analysis workspace refinements", () => {
  it("shows sticky section navigation only for sections present and links to the brief editor", async () => {
    mockProject(baseState());
    window.history.replaceState({}, "", "/projects/proj1");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByTestId("section-nav")).toBeInTheDocument();
    expect(screen.getByTestId("section-nav-overview")).toHaveTextContent("Overview");
    expect(screen.getByTestId("section-nav-confirmed")).toHaveTextContent("Confirmed Scope");
    expect(screen.getByTestId("section-nav-unclear")).toHaveTextContent("Needs Clarification");
    expect(screen.getByTestId("section-nav-contradictions")).toHaveTextContent("Contradictions");
    expect(screen.getByTestId("section-nav-missing")).toHaveTextContent("Missing Decisions");
    expect(screen.getByTestId("section-nav-clarification")).toHaveTextContent("Client Clarification");
    expect(screen.getByTestId("section-nav-brief")).toHaveTextContent("Final Brief");
    // In-page links target the real section anchors.
    expect(screen.getByTestId("section-nav-confirmed")).toHaveAttribute("href", "#confirmed-scope");
    expect(screen.getByTestId("section-nav-clarification")).toHaveAttribute("href", "#decision-centre");
    await user.click(screen.getByTestId("section-nav-confirmed"));
    expect(screen.getByTestId("section-nav-confirmed")).toHaveAttribute("aria-current", "location");
    await user.click(screen.getByTestId("section-nav-brief"));
    expect(await screen.findByRole("heading", { name: "Final brief editor" })).toBeInTheDocument();
  });

  it("hides navigation items for sections without content", async () => {
    const base = baseState();
    mockProject(
      baseState({
        analysis: { ...base.analysis!, contradictions: [], missing_decisions: [], questions: [] },
        questions: [],
      }),
    );
    window.history.replaceState({}, "", "/projects/proj1");
    render(<App />);
    await screen.findByTestId("section-nav");
    expect(screen.getByTestId("section-nav-confirmed")).toBeInTheDocument();
    expect(screen.getByTestId("section-nav-unclear")).toBeInTheDocument();
    expect(screen.getByTestId("section-nav-brief")).toBeInTheDocument();
    expect(screen.queryByTestId("section-nav-contradictions")).toBeNull();
    expect(screen.queryByTestId("section-nav-missing")).toBeNull();
    expect(screen.queryByTestId("section-nav-clarification")).toBeNull();
  });

  it("explains when a supported, clear requirement still needs implementation decisions", async () => {
    const base = baseState();
    const supported = {
      ...base.analysis!.confirmed_requirements[0],
      semantic_checks: [
        { check_id: "R1", claim: "Online menu", evidence_quote: "with an online menu", source_id: "src1", relation: "entails" as const, confidence: 0.95, optional: false, explanation: "The quote directly states the menu.", method: "ai" as const },
      ],
    };
    mockProject(
      baseState({
        analysis: {
          ...base.analysis!,
          confirmed_requirements: [supported],
          missing_decisions: [{ ...base.analysis!.missing_decisions[0], id: "MD-1", title: "Menu structure", related_requirement_ids: ["R1"] }],
        },
      }),
    );
    window.history.replaceState({}, "", "/projects/proj1");
    render(<App />);
    expect(await screen.findByTestId("requirement-R1")).toBeInTheDocument();
    const verdict = screen.getByTestId("verdict-R1");
    expect(verdict).toHaveTextContent(/Support check/);
    expect(verdict).toHaveTextContent(/Supported by evidence/);
    expect(verdict).toHaveTextContent(/Clarity check/);
    expect(verdict).toHaveTextContent(/Clear/);
    const note = screen.getByTestId("decision-note-R1");
    expect(note).toHaveTextContent(/Supported and clearly stated/);
    expect(note).toHaveTextContent(/still needs implementation decision/);
    expect(note).toHaveTextContent(/Menu structure/);
    // Classification is unchanged: it remains in Confirmed scope.
    expect(screen.getByRole("heading", { name: "Confirmed scope" })).toBeInTheDocument();
  });

  it("shows a project context sidebar with real scope counts, next action and sources management", async () => {
    const project = baseState();
    const fetchMock = mockProject(project);
    window.history.replaceState({}, "", "/projects/proj1");
    const user = userEvent.setup();
    render(<App />);

    const sidebar = await screen.findByTestId("project-context-sidebar");
    expect(within(sidebar).getByLabelText("Original request with evidence")).toBeInTheDocument();
    expect(within(sidebar).getByTestId("scope-overview")).toBeInTheDocument();
    expect(screen.getByTestId("scope-confirmed-count")).toHaveTextContent("2");
    expect(screen.getByTestId("scope-open-questions-count")).toHaveTextContent("3");
    expect(screen.getByTestId("scope-blockers-count")).toHaveTextContent("1");
    expect(screen.getByTestId("context-next-action")).toHaveTextContent(/Review client clarification questions/i);

    // Existing sources manager now lives in the sidebar, with a collapsed Add more evidence control.
    expect(within(sidebar).getByTestId("sources-manager")).toBeInTheDocument();
    expect(within(sidebar).getByTestId("sources-list")).toHaveTextContent("Client request");
    expect(screen.getAllByTestId("sources-manager")).toHaveLength(1);
    const details = screen.getByTestId("add-evidence") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(within(details).getByText("Add more evidence")).toBeInTheDocument();
    expect(within(details).getByTestId("add-source-text")).toBeInTheDocument();
    expect(within(details).getByTestId("add-source-files")).toBeInTheDocument();
    await user.click(within(details).getByText("Add more evidence"));
    expect(details.open).toBe(true);

    // Add more evidence through the existing form.
    await user.type(screen.getByTestId("add-source-text"), "Additional client notes");
    await user.click(screen.getByTestId("add-source-submit"));
    await waitFor(() => expect(screen.getByTestId("sources-list")).toHaveTextContent("Pasted text"));
    const postCall = fetchMock.mock.calls.find(([u, init]) => String(u).endsWith("/api/projects/proj1/sources") && ((init as RequestInit | undefined)?.method || "").toUpperCase() === "POST");
    expect(JSON.parse(String((postCall![1] as RequestInit).body))).toEqual({ text: "Additional client notes" });

    // Remove an existing source from the sidebar.
    await user.click(screen.getByRole("button", { name: "Remove Client request" }));
    await waitFor(() => expect(screen.getByTestId("sources-list")).not.toHaveTextContent("Client request"));
    expect(fetchMock.mock.calls.some(([u, init]) => String(u).includes("/api/projects/proj1/sources/src1") && ((init as RequestInit | undefined)?.method || "").toUpperCase() === "DELETE")).toBe(true);
  });

  it("points the context shortcut to the brief editor when no clarification questions remain open", async () => {
    const base = baseState();
    mockProject(
      baseState({
        questions: base.questions.map((q) => ({ ...q, status: "resolved", round_id: "r1", round_number: 1 })),
      }),
    );
    window.history.replaceState({}, "", "/projects/proj1");
    const user = userEvent.setup();
    render(<App />);
    const shortcut = await screen.findByTestId("context-next-action");
    expect(shortcut).toHaveTextContent(/Open brief editor/i);
    expect(screen.getByTestId("scope-open-questions-count")).toHaveTextContent("0");
    expect(screen.getByTestId("scope-blockers-count")).toHaveTextContent("0");
    await user.click(shortcut);
    expect(await screen.findByRole("heading", { name: "Final brief editor" })).toBeInTheDocument();
  });
});
