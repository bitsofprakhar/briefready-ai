import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { SharePanel } from "../components/SharePanel";
import { analysisFixture, ORIGINAL_TEXT } from "./fixtures";
import type { ClarificationRoundInfo, ProjectQuestion, ProjectState, RoundQuestionInfo, ShareTokenInfo } from "../types/analysis";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

const OWNER_KEY = "owner-key-test-1234567890";

function projectQuestion(overrides: Partial<ProjectQuestion> = {}): ProjectQuestion {
  return {
    id: "q1",
    question_key: "k1",
    priority: "blocker",
    kind: "contradiction",
    question: analysisFixture.questions[0].question,
    why_it_matters: "The two statements conflict.",
    related_requirement_ids: [],
    related_decision_key: "",
    source_quotes: [],
    status: "pending",
    round_id: "",
    round_number: null,
    resolution_summary: "",
    answer_text: "",
    ...overrides,
  };
}

/** The three project questions mirror the analysis fixture so the Decision Centre checkboxes are enabled. */
function defaultQuestions(): ProjectQuestion[] {
  return [
    projectQuestion({ id: "q1", question_key: "k1", priority: "blocker", kind: "contradiction", question: analysisFixture.questions[0].question }),
    projectQuestion({
      id: "q2",
      question_key: "k2",
      priority: "high",
      kind: "missing_decision",
      question: analysisFixture.questions[1].question,
      why_it_matters: "Without a budget range the scope cannot be sized.",
    }),
    projectQuestion({
      id: "q3",
      question_key: "k3",
      priority: "medium",
      kind: "unclear_requirement",
      question: analysisFixture.questions[2].question,
      why_it_matters: "Design direction is subjective.",
    }),
  ];
}

function roundQuestion(overrides: Partial<RoundQuestionInfo> = {}): RoundQuestionInfo {
  return {
    id: "rq1",
    round_id: "r1",
    question_id: "q1",
    status: "shared",
    priority: "blocker",
    kind: "contradiction",
    question: analysisFixture.questions[0].question,
    why_it_matters: "The two statements conflict.",
    related_requirement_ids: [],
    related_decision_key: "",
    source_quotes: [],
    resolution_summary: "",
    resolved_at: null,
    updated_at: new Date().toISOString(),
    answer_text: "",
    answered_at: null,
    ...overrides,
  };
}

function makeRound(overrides: Partial<ClarificationRoundInfo> = {}): ClarificationRoundInfo {
  return {
    id: "r1",
    round_number: 1,
    status: "open",
    context_message: "",
    created_at: new Date().toISOString(),
    closed_at: null,
    questions: [roundQuestion()],
    share_tokens: [],
    ...overrides,
  };
}

function baseState(overrides: Partial<ProjectState> = {}): ProjectState {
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
    questions: defaultQuestions(),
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

function sseEmpty() {
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      c.enqueue(new TextEncoder().encode(": connected\n\n"));
      c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

interface MockOptions {
  onShare?: (body: Record<string, unknown>) => void;
}

function mockProject(project: ProjectState, opts: MockOptions = {}) {
  const expiresAt = new Date(Date.now() + 3 * 86400000).toISOString();
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method || "GET").toUpperCase();
    if (url.endsWith("/api/health")) {
      return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "m", max_input_chars: 12000, rate_limit_per_minute: 10 });
    }
    if (url.endsWith("/api/projects") && method === "GET") return jsonResponse({ projects: [] });
    if (url.endsWith("/api/projects") && method === "POST") return jsonResponse({ ...project, owner_key: OWNER_KEY });
    if (url.includes("/api/projects/proj1/events")) return sseEmpty();
    if (url.endsWith("/api/projects/proj1") && method === "GET") return jsonResponse(project);
    if (url.endsWith("/api/projects/proj1/changes")) return jsonResponse({ from_version: 1, to_version: 1, added: [], removed: [], changed: [] });
    if (url.endsWith("/api/projects/proj1/rounds") && method === "POST") {
      const body = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
      opts.onShare?.(body);
      const round = makeRound({
        id: "round1",
        round_number: 1,
        status: "open",
        context_message: String(body.context_message || ""),
        share_tokens: [
          {
            id: "tok1",
            round_id: "round1",
            created_at: new Date().toISOString(),
            expires_at: expiresAt,
            revoked_at: null,
            revoked_reason: "",
            active: true,
            use_count: 0,
            last_accessed_at: null,
          },
        ],
      });
      // Simulate the server state after round creation so the refresh shows the round history.
      project.rounds = [round];
      project.share_tokens = round.share_tokens;
      project.questions = project.questions.map((q) => (body.question_ids as string[]).includes(q.id) ? { ...q, status: "shared", round_id: "round1", round_number: 1 } : q);
      return jsonResponse({ ...round, share_url: "http://localhost/c/secret-token-abc", share_path: "/c/secret-token-abc", token: "secret-token-abc" }, 201);
    }
    return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("briefready.owner_key", OWNER_KEY);
  window.history.replaceState({}, "", "/projects/proj1");
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

describe("Client Clarification Workspace", () => {
  it("explains the three-step workflow, shows real selection counts and names the primary action", async () => {
    mockProject(baseState());
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Client Clarification Workspace" })).toBeInTheDocument();
    const steps = screen.getByTestId("clarification-steps");
    expect(within(steps).getByText("Select clarification questions")).toBeInTheDocument();
    expect(within(steps).getByText("Generate and share a secure link")).toBeInTheDocument();
    expect(within(steps).getByText("Receive client answers automatically")).toBeInTheDocument();

    // Blocker + high questions are pre-selected by the existing page logic.
    await waitFor(() => expect(screen.getByTestId("selected-question-count")).toHaveTextContent("2 selected"));
    expect(screen.getByTestId("selected-blocker-count")).toHaveTextContent("1 blocker selected");
    expect(screen.getByTestId("selected-high-count")).toHaveTextContent("1 high-priority selected");
    expect(screen.queryByTestId("selected-other-count")).toBeNull();

    const button = screen.getByTestId("share-with-client");
    expect(button).toHaveTextContent("Generate Client Clarification Link");
    expect(button).toBeEnabled();
    expect(screen.getByText(/Generate a secure link and share it with your client via WhatsApp or email\. No client account is required\. Answers automatically appear in your workspace\./)).toBeInTheDocument();
    expect(screen.getByTestId("share-not-sent-note")).toHaveTextContent(/does not send a message automatically/i);

    // Steps reflect the real state: step 1 done, step 2 current, step 3 upcoming.
    const stepItems = within(steps).getAllByRole("listitem");
    expect(stepItems[0]).toHaveAttribute("data-step-state", "done");
    expect(stepItems[1]).toHaveAttribute("data-step-state", "current");
    expect(stepItems[2]).toHaveAttribute("data-step-state", "upcoming");

    // Selected questions carry a visible selection indicator.
    expect(screen.getByTestId("selected-indicator-Q-1")).toBeInTheDocument();
    expect(screen.queryByTestId("selected-indicator-Q-3")).toBeNull();
  });

  it("updates counts, indicators and the button state when questions are selected and deselected", async () => {
    mockProject(baseState());
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole("heading", { name: "Client Clarification Workspace" });

    // Add the medium-priority question.
    await user.click(screen.getByTestId("select-question-Q-3"));
    expect(screen.getByTestId("selected-question-count")).toHaveTextContent("3 selected");
    expect(screen.getByTestId("selected-other-count")).toHaveTextContent("1 other selected");
    expect(screen.getByTestId("selected-indicator-Q-3")).toBeInTheDocument();

    // Remove the blocker and high questions.
    await user.click(screen.getByTestId("select-question-Q-1"));
    await user.click(screen.getByTestId("select-question-Q-2"));
    expect(screen.getByTestId("selected-question-count")).toHaveTextContent("1 selected");
    expect(screen.queryByTestId("selected-blocker-count")).toBeNull();
    expect(screen.queryByTestId("selected-high-count")).toBeNull();
    expect(screen.getByTestId("selected-other-count")).toHaveTextContent("1 other selected");
    expect(screen.queryByTestId("selected-indicator-Q-1")).toBeNull();
    expect(screen.getByTestId("share-with-client")).toBeEnabled();

    // Deselect the last question: the action is disabled with an explanatory hint.
    await user.click(screen.getByTestId("select-question-Q-3"));
    expect(screen.getByTestId("selected-question-count")).toHaveTextContent("0 selected");
    expect(screen.getByTestId("share-with-client")).toBeDisabled();
    expect(screen.getByText(/Select at least one question in the list below to enable link generation\./)).toBeInTheDocument();
  });

  it("generates a link, shows copy/WhatsApp/email actions, expiry and waiting status without storing the token", async () => {
    let shareBody: Record<string, unknown> | null = null;
    mockProject(baseState(), { onShare: (b) => (shareBody = b) });
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole("heading", { name: "Client Clarification Workspace" });

    await user.type(screen.getByLabelText(/Short message for your client/i), "Please confirm these details.");
    await user.selectOptions(screen.getByLabelText(/Link expires in/i), "3");
    await user.click(screen.getByTestId("share-with-client"));

    const panel = await screen.findByTestId("created-link");
    expect(within(panel).getByRole("heading", { name: "Your client clarification link is ready." })).toBeInTheDocument();
    expect(screen.getByTestId("share-link-url")).toHaveTextContent("http://localhost/c/secret-token-abc");
    expect(shareBody).toMatchObject({ question_ids: ["q1", "q2"], expires_in_days: 3, context_message: "Please confirm these details." });

    // Prominent copy action writes the exact link.
    const copyButton = screen.getByTestId("copy-share-link");
    expect(copyButton).toHaveTextContent("Copy Link");
    await user.click(copyButton);
    expect(await navigator.clipboard.readText()).toBe("http://localhost/c/secret-token-abc");
    expect(copyButton).toHaveTextContent("Copied link");

    // WhatsApp and email use plain browser links and carry the secure link plus the optional message.
    const whatsapp = screen.getByTestId("share-whatsapp");
    expect(whatsapp).toHaveAttribute("target", "_blank");
    expect(whatsapp).toHaveAttribute("rel", "noopener noreferrer");
    expect(whatsapp.getAttribute("href")).toMatch(/^https:\/\/wa\.me\/\?text=/);
    const whatsappText = decodeURIComponent(whatsapp.getAttribute("href") || "");
    expect(whatsappText).toContain("http://localhost/c/secret-token-abc");
    expect(whatsappText).toContain("Please confirm these details.");

    const email = screen.getByTestId("share-email");
    expect(email.getAttribute("href")).toMatch(/^mailto:\?subject=/);
    const emailText = decodeURIComponent(email.getAttribute("href") || "");
    expect(emailText).toContain("Clarification questions for Bakery Website");
    expect(emailText).toContain("http://localhost/c/secret-token-abc");

    // Expiry information and waiting-for-client status come from the created round.
    expect(screen.getByTestId("share-expiry")).toHaveTextContent(/Link expires .*3 days/);
    expect(screen.getByTestId("created-link-status")).toHaveTextContent("Waiting for client answers");
    expect(screen.getByTestId("created-link-waiting")).toHaveTextContent(/Answers appear here automatically/i);

    // The live status card reflects the open round waiting for the client.
    expect(await screen.findByTestId("round-1")).toBeInTheDocument();
    const status = screen.getByTestId("collaboration-status");
    expect(status).toHaveAttribute("data-stage", "awaiting");
    expect(screen.getByTestId("collaboration-status-label")).toHaveTextContent("Waiting for client answers");

    // Security: the token is only held in component state, never persisted.
    expect(localStorage.getItem("briefready.owner_key")).toBe(OWNER_KEY);
    expect(JSON.stringify(localStorage)).not.toContain("secret-token-abc");
  });

  it("shows partial-answer progress and the client's answer in real time state", async () => {
    const round = makeRound({
      questions: [
        roundQuestion({ id: "rq1", question_id: "q1", status: "answered", answer_text: "Only submit orders and pay outside the website." }),
        roundQuestion({ id: "rq2", question_id: "q2", priority: "high", kind: "missing_decision", question: analysisFixture.questions[1].question }),
      ],
    });
    mockProject(
      baseState({
        rounds: [round],
        questions: defaultQuestions().map((q) => (q.id === "q1" ? { ...q, status: "answered", round_id: "r1", round_number: 1, answer_text: "Only submit orders and pay outside the website." } : q)),
      }),
    );
    render(<App />);
    const status = await screen.findByTestId("collaboration-status");
    expect(status).toHaveAttribute("data-stage", "partial");
    expect(screen.getByTestId("collaboration-status-label")).toHaveTextContent("Partially answered");
    expect(screen.getByTestId("collaboration-status-detail")).toHaveTextContent(/Responses received: 1\/2 · Questions resolved: 0\/2/);
    expect(within(status).getByText("Answers received")).toHaveAttribute("aria-current", "step");
    expect(screen.getByTestId("round-answer-q1")).toHaveTextContent("Only submit orders and pay outside the website.");
  });

  it("shows clarifications resolved and brief updated states from existing project state", async () => {
    const resolvedRound = makeRound({
      status: "closed",
      questions: [roundQuestion({ status: "resolved", answer_text: "Only submit orders.", resolution_summary: "The client's answer resolves this conflict." })],
    });
    const resolvedState = baseState({
      rounds: [resolvedRound],
      questions: defaultQuestions().map((q) => (q.id === "q1" ? { ...q, status: "resolved", round_id: "r1", round_number: 1, answer_text: "Only submit orders." } : q)),
    });
    mockProject(resolvedState);
    const { unmount } = render(<App />);
    expect(await screen.findByTestId("collaboration-status")).toHaveAttribute("data-stage", "resolved");
    expect(screen.getByTestId("collaboration-status-label")).toHaveTextContent("Clarifications resolved");
    unmount();

    const pending = {
      ...baseState().brief_versions[0],
      id: "bv2",
      version_number: 2,
      source: "regenerated",
      status: "pending_review",
      markdown: undefined,
    };
    mockProject(baseState({ ...resolvedState, analysis_version: 2, pending_brief: pending }));
    render(<App />);
    expect(await screen.findByTestId("collaboration-status")).toHaveAttribute("data-stage", "brief_updated");
    expect(screen.getByTestId("collaboration-status-label")).toHaveTextContent("Clarifications resolved — brief updated");
    expect(screen.getByTestId("collaboration-status-detail")).toHaveTextContent(/v2/);
  });

  it("shows the requirement revalidation state while a revalidation is running", () => {
    const round = makeRound({
      questions: [roundQuestion({ status: "answered", answer_text: "Only submit orders and pay outside the website." })],
    });
    const token: ShareTokenInfo[] = [];
    render(
      <SharePanel
        projectId="proj1"
        projectTitle="Bakery Website"
        questions={defaultQuestions().map((q) => ({ ...q, status: "answered", round_id: "r1", round_number: 1 }))}
        selectedIds={new Set()}
        rounds={[round]}
        tokens={token}
        revalidating
        analysisVersion={2}
        pendingBriefVersion={null}
        onChanged={() => undefined}
        onClearSelection={() => undefined}
      />,
    );
    const status = screen.getByTestId("collaboration-status");
    expect(status).toHaveAttribute("data-stage", "revalidating");
    expect(screen.getByTestId("collaboration-status-label")).toHaveTextContent("Requirement revalidation running");
    expect(within(status).getByText("Revalidating")).toHaveAttribute("aria-current", "step");
  });

  it("shows a clear empty state when no clarification questions were generated", async () => {
    mockProject(
      baseState({
        questions: [],
        analysis: { ...baseState().analysis!, questions: [] },
      }),
    );
    render(<App />);
    const empty = await screen.findByTestId("clarification-empty");
    expect(empty).toHaveTextContent("No clarification questions to share");
    expect(screen.queryByTestId("share-with-client")).toBeNull();
  });
});
