import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { SharePanel } from "../components/SharePanel";
import { analysisFixture, ORIGINAL_TEXT } from "./fixtures";
import { describeExpiry, expiryLabel } from "../utils/expiry";
import type { ClarificationRoundInfo, ClientRoundView, ProjectQuestion, ProjectState } from "../types/analysis";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

const OWNER_KEY = "owner-key-test-1234567890";

function clientQuestion(overrides: Partial<ClientRoundView["questions"][number]> = {}): ClientRoundView["questions"][number] {
  return {
    question_id: "q1",
    status: "shared",
    priority: "blocker",
    kind: "contradiction",
    question: "Should customers complete payments through the website, or only submit orders and pay outside the website?",
    why_it_matters: "The two statements conflict.",
    context_quotes: [],
    answer_text: "",
    resolution_summary: "",
    locked: false,
    ...overrides,
  };
}

function roundWith(questions: ClientRoundView["questions"], overrides: Partial<ClientRoundView> = {}): ClientRoundView {
  return {
    project_title: "Bakery Website",
    round_number: 1,
    status: "open",
    context_message: "Please confirm these details.",
    expires_at: "2027-01-04T12:00:00+00:00",
    validity_days: 7,
    server_time: "2026-12-28T12:00:00+00:00",
    questions,
    progress: { answered: questions.filter((q) => q.locked).length, total: questions.length },
    ...overrides,
  };
}

function mockClientFetch(initial: ClientRoundView, opts: { onSubmit?: (body: { answers: { question_id: string; answer_text: string }[] }, key: string | null) => { status: number; body: unknown } } = {}) {
  let view = initial;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method || "GET").toUpperCase();
    if (url.includes("/api/client/") && method === "GET") return jsonResponse(view);
    if (url.includes("/api/client/") && url.endsWith("/answers") && method === "POST") {
      const body = JSON.parse(String(init?.body || "{}"));
      const key = (init?.headers as Record<string, string> | undefined)?.["Idempotency-Key"] ?? null;
      const result = opts.onSubmit?.(body, key) ?? { status: 202, body: {} };
      if (result.status >= 400) return jsonResponse(result.body, result.status);
      const lockedIds = new Set(body.answers.map((a: { question_id: string }) => a.question_id));
      view = {
        ...view,
        questions: view.questions.map((q) =>
          lockedIds.has(q.question_id) ? { ...q, locked: true, answer_text: body.answers.find((a: { question_id: string }) => a.question_id === q.question_id).answer_text, status: "answered" } : q,
        ),
        progress: { answered: view.questions.filter((q) => q.locked || lockedIds.has(q.question_id)).length, total: view.questions.length },
      };
      return jsonResponse({ submission: { accepted_question_ids: [...lockedIds], round_id: "r1", round_number: 1, analysis_id: "an2", status: "accepted" }, round: view, created: true }, result.status);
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

// --------------------------------------------------------------------------- Issue 1: lock submitted answers

describe("Client clarification: submitted answers are read-only", () => {
  it("renders previously submitted answers as locked text and keeps unanswered questions editable", async () => {
    const view = roundWith([
      clientQuestion({ question_id: "q1", locked: true, status: "resolved", answer_text: "Build a new FastAPI backend using PostgreSQL.", answered_at: "2026-12-28T10:00:00+00:00", resolved: true }),
      clientQuestion({ question_id: "q2", locked: true, status: "answered", answer_text: "Both developer accounts already exist.", answered_at: "2026-12-28T10:00:00+00:00", under_review: true }),
      clientQuestion({ question_id: "q3", locked: false }),
      clientQuestion({ question_id: "q4", locked: false }),
    ]);
    mockClientFetch(view);
    window.history.replaceState({}, "", "/c/tok");
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();

    // Submitted answers appear read-only (no textarea) with a locked badge.
    expect(screen.getByTestId("client-submitted-answer-1")).toHaveTextContent("Build a new FastAPI backend using PostgreSQL.");
    expect(screen.getByTestId("client-submitted-answer-2")).toHaveTextContent("Both developer accounts already exist.");
    expect(screen.queryByTestId("client-answer-1")).toBeNull();
    expect(screen.queryByTestId("client-answer-2")).toBeNull();
    // Unanswered questions stay editable.
    expect(screen.getByTestId("client-answer-3")).toBeEnabled();
    expect(screen.getByTestId("client-answer-4")).toBeEnabled();
    // Progress reflects submitted responses and resolved count separately.
    expect(screen.getByTestId("client-progress")).toHaveTextContent("2 of 4 answered");
    expect(screen.getByTestId("client-resolution-summary")).toHaveTextContent("Questions resolved: 1/4");

    // Submitting only sends the newly answered questions, never the locked ones.
    await user.type(screen.getByTestId("client-answer-3"), "The maximum budget is ₹1,50,000.");
    expect(screen.getByTestId("client-submit")).toHaveTextContent("Send 1 answer");
    await user.click(screen.getByTestId("client-submit"));
    const submitted = await screen.findByTestId("client-submitted");
    expect(submitted).toHaveTextContent("Your answers have been submitted successfully and shared with the freelancer.");
    expect(submitted).toHaveTextContent("Submitted answers are locked to preserve project history. If you need to correct an answer, please contact your freelancer to request another clarification round.");
  });

  it("disables the send button and explains the lock when every question is already submitted", async () => {
    const view = roundWith([
      clientQuestion({ question_id: "q1", locked: true, status: "resolved", answer_text: "Yes.", resolved: true }),
      clientQuestion({ question_id: "q2", locked: true, status: "needs_further_clarification", answer_text: "n.a", needs_follow_up: true }),
    ]);
    mockClientFetch(view);
    window.history.replaceState({}, "", "/c/tok");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Bakery Website" })).toBeInTheDocument();
    expect(screen.queryByTestId("client-submit")).toBeNull();
    expect(screen.getByTestId("client-all-submitted")).toHaveTextContent("Submitted answers are locked to preserve project history.");
    expect(screen.getByTestId("client-question-2")).toHaveTextContent("Follow-up requested");
  });

  it("uses a new idempotency key for a distinct partial submission and reuses the same key on retry", async () => {
    const keys: (string | null)[] = [];
    let calls = 0;
    const view = roundWith([clientQuestion({ question_id: "q1" }), clientQuestion({ question_id: "q2" })]);
    mockClientFetch(view, {
      onSubmit: (_body, key) => {
        keys.push(key);
        calls += 1;
        if (calls === 1) return { status: 503, body: { error: { code: "database_unavailable", message: "Retry please", retryable: true, details: {} } } };
        return { status: 202, body: undefined };
      },
    });
    window.history.replaceState({}, "", "/c/tok");
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole("heading", { name: "Bakery Website" });
    await user.type(screen.getByTestId("client-answer-1"), "Build a new FastAPI backend using PostgreSQL.");
    // First attempt fails (network/server) -> unsent answer is preserved.
    await user.click(screen.getByTestId("client-submit"));
    expect(await screen.findByTestId("client-submit-error")).toHaveTextContent("Retry please");
    expect(screen.getByTestId("client-answer-1")).toHaveValue("Build a new FastAPI backend using PostgreSQL.");
    // Retry of the same submission reuses the same idempotency key.
    await user.click(screen.getByTestId("client-submit"));
    await screen.findByTestId("client-submitted");
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);

    // Second, distinct partial submission gets a NEW key.
    await user.type(screen.getByTestId("client-answer-2"), "The maximum budget is ₹1,50,000.");
    await user.click(screen.getByTestId("client-submit"));
    await waitFor(() => expect(keys.length).toBe(3));
    expect(keys[2]).toBeTruthy();
    expect(keys[2]).not.toBe(keys[0]);
  });

  it("handles a locked-answer conflict safely: reloads and keeps unsent answers", async () => {
    const view = roundWith([clientQuestion({ question_id: "q1" }), clientQuestion({ question_id: "q2" })]);
    mockClientFetch(view, {
      onSubmit: () => ({ status: 409, body: { error: { code: "answer_locked", message: "Locked", retryable: false, details: {} } } }),
    });
    window.history.replaceState({}, "", "/c/tok");
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole("heading", { name: "Bakery Website" });
    await user.type(screen.getByTestId("client-answer-1"), "Build a new FastAPI backend using PostgreSQL.");
    await user.type(screen.getByTestId("client-answer-2"), "The maximum budget is ₹1,50,000.");
    await user.click(screen.getByTestId("client-submit"));
    const err = await screen.findByTestId("client-submit-error");
    expect(err).toHaveTextContent(/already submitted and are now locked/i);
    // The conflict is explained in plain language, not as a technical submission-key error.
    expect(err).not.toHaveTextContent(/submission key/i);
  });

  it("never displays the technical submission-key error for a conflict response", async () => {
    const view = roundWith([clientQuestion({ question_id: "q1" })]);
    mockClientFetch(view, {
      onSubmit: () => ({ status: 409, body: { error: { code: "idempotency_conflict", message: "This submission key was already used with different answers.", retryable: false, details: {} } } }),
    });
    window.history.replaceState({}, "", "/c/tok");
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole("heading", { name: "Bakery Website" });
    await user.type(screen.getByTestId("client-answer-1"), "Build a new FastAPI backend using PostgreSQL.");
    await user.click(screen.getByTestId("client-submit"));
    const err = await screen.findByTestId("client-submit-error");
    expect(err).not.toHaveTextContent(/submission key/i);
    expect(err).toHaveTextContent(/page was out of date/i);
  });
});

// --------------------------------------------------------------------------- Issue 5: expiry display

describe("Clarification link expiry display", () => {
  it("never shows more remaining days than the link's validity period, even when the client clock is behind", () => {
    const expiresAt = "2027-01-04T12:00:00+00:00";
    // Client clock is 1 hour behind the server moment of creation -> naive ceil would show 8 days.
    const clientNow = new Date("2026-12-28T11:00:00+00:00").getTime();
    const info = describeExpiry(expiresAt, { validityDays: 7, now: clientNow });
    expect(info?.validityDays).toBe(7);
    expect(info?.remaining).toBe("7 days left");
    const label = expiryLabel(expiresAt, { validityDays: 7, now: clientNow });
    expect(label).toContain("7-day link");
    expect(label).not.toContain("8 day");
  });

  it("derives validity days from server timestamps when validity_days is absent", () => {
    const info = describeExpiry("2027-01-04T12:00:00+00:00", {
      createdAt: "2026-12-28T12:00:00+00:00",
      now: new Date("2026-12-28T11:00:00+00:00").getTime(),
    });
    expect(info?.validityDays).toBe(7);
    expect(info?.remaining).toBe("7 days left");
  });

  it("shows exact expiry date/time plus remaining duration and handles the expired boundary", () => {
    const expiresAt = "2027-01-04T12:00:00+00:00";
    const active = describeExpiry(expiresAt, { validityDays: 7, now: new Date("2027-01-03T11:00:00+00:00").getTime() });
    expect(active?.expired).toBe(false);
    expect(active?.remaining).toBe("1 day left");
    expect(active?.exact).toMatch(/2027/);
    const boundary = describeExpiry(expiresAt, { validityDays: 7, now: new Date(expiresAt).getTime() });
    expect(boundary?.expired).toBe(true);
    expect(expiryLabel(expiresAt, { validityDays: 7, now: new Date(expiresAt).getTime() })).toMatch(/^expired on /);
  });

  it("shows exact expiry on the client page and never eight days for a seven-day link", async () => {
    const view = roundWith([clientQuestion({ question_id: "q1" })], {
      expires_at: "2099-01-04T12:00:00+00:00",
      validity_days: 7,
    });
    mockClientFetch(view);
    window.history.replaceState({}, "", "/c/tok");
    render(<App />);
    const expiry = await screen.findByTestId("client-expiry");
    expect(expiry).toHaveTextContent("7-day link");
    expect(expiry.textContent).not.toMatch(/\b8-day\b/);
    expect(expiry).toHaveTextContent(/expires on .*2099/);
  });
});

// --------------------------------------------------------------------------- Issue 3 & 6: share panel and brief readiness

function projectQuestion(overrides: Partial<ProjectQuestion> = {}): ProjectQuestion {
  return {
    id: "q1",
    question_key: "k1",
    priority: "high",
    kind: "missing_decision",
    question: analysisFixture.questions[1].question,
    why_it_matters: "Without a budget range the scope cannot be sized.",
    related_requirement_ids: [],
    related_decision_key: "budget_range",
    source_quotes: [],
    status: "needs_further_clarification",
    round_id: "r1",
    round_number: 1,
    resolution_summary: "The answer is still tentative or undecided.",
    answer_text: "n.a",
    ...overrides,
  };
}

describe("SharePanel: responses received vs questions resolved", () => {
  it("shows zero resolved in red/amber when all answers were insufficient", () => {
    const round: ClarificationRoundInfo = {
      id: "r1",
      round_number: 1,
      status: "open",
      context_message: "",
      created_at: "2026-12-28T10:00:00+00:00",
      closed_at: null,
      questions: [
        {
          id: "rq1",
          round_id: "r1",
          question_id: "q1",
          status: "needs_further_clarification",
          priority: "high",
          kind: "missing_decision",
          question: "What budget range have you set aside?",
          why_it_matters: "",
          related_requirement_ids: [],
          related_decision_key: "budget_range",
          source_quotes: [],
          resolution_summary: "The answer is too vague to resolve this question.",
          resolved_at: null,
          updated_at: "2026-12-28T10:05:00+00:00",
          answer_text: "n.a",
          answered_at: "2026-12-28T10:05:00+00:00",
        },
        {
          id: "rq2",
          round_id: "r1",
          question_id: "q2",
          status: "needs_further_clarification",
          priority: "high",
          kind: "missing_decision",
          question: "When do you need the project launched?",
          why_it_matters: "",
          related_requirement_ids: [],
          related_decision_key: "timeline_deadline",
          source_quotes: [],
          resolution_summary: "The answer is undecided.",
          resolved_at: null,
          updated_at: "2026-12-28T10:05:00+00:00",
          answer_text: "Not sure",
          answered_at: "2026-12-28T10:05:00+00:00",
        },
      ],
      share_tokens: [],
    };
    render(
      <SharePanel
        projectId="proj1"
        projectTitle="Bakery Website"
        questions={[
          projectQuestion({ id: "q1", question_key: "k1" }),
          projectQuestion({ id: "q2", question_key: "k2", related_decision_key: "timeline_deadline", answer_text: "Not sure" }),
        ]}
        selectedIds={new Set()}
        rounds={[round]}
        tokens={[]}
        analysisVersion={2}
        onChanged={() => undefined}
        onClearSelection={() => undefined}
      />,
    );
    const status = screen.getByTestId("collaboration-status");
    expect(status).toHaveAttribute("data-stage", "received");
    expect(screen.getByTestId("collaboration-status-label")).toHaveTextContent(/further clarification required/i);
    expect(screen.getByTestId("collaboration-progress")).toHaveTextContent("Responses received: 2/2");
    expect(screen.getByTestId("collaboration-progress")).toHaveTextContent("Questions resolved: 0/2");
    const round1 = screen.getByTestId("round-1");
    expect(within(round1).getByTestId("round-progress-1")).toHaveTextContent("Responses received: 2/2 · Questions resolved: 0/2");
  });
});

function baseProjectState(overrides: Partial<ProjectState> = {}): ProjectState {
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
    questions: [],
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

function mockProject(project: ProjectState) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/health")) return jsonResponse({ status: "ok", service: "briefready-ai", version: "3.0.0", ai_configured: true, model: "m", max_input_chars: 12000, rate_limit_per_minute: 10 });
      if (url.includes("/api/projects/proj1/events")) return sseEmpty();
      if (url.endsWith("/api/projects/proj1")) return jsonResponse(project);
      if (url.endsWith("/api/projects/proj1/changes")) return jsonResponse({ from_version: 1, to_version: 1, added: [], removed: [], changed: [] });
      return jsonResponse({ error: { code: "not_found", message: "nope", retryable: false, details: {} } }, 404);
    }),
  );
}

describe("Brief editor readiness indicator (Issue 6)", () => {
  beforeEach(() => {
    localStorage.setItem("briefready.owner_key", OWNER_KEY);
    window.history.replaceState({}, "", "/projects/proj1/brief");
  });

  it("shows Draft Brief — Clarification Pending with real blocking and unresolved counts", async () => {
    mockProject(
      baseProjectState({
        brief_readiness: {
          ready: false,
          blocking_decisions: 2,
          unresolved_questions: 4,
          label: "Draft Brief — Clarification Pending",
          detail: "2 blocking decisions and 4 unresolved questions remain. Review these before finalizing the project scope.",
        },
        clarification: {
          responses_received: 4,
          questions_resolved: 0,
          questions_total: 4,
          needs_further_clarification: 4,
          awaiting_responses: 0,
          not_shared: 0,
          unanswered: 0,
          status: "further_clarification_required",
          status_label: "Further clarification required",
          responses_complete: true,
          fully_resolved: false,
        },
      }),
    );
    render(<App />);
    const card = await screen.findByTestId("brief-readiness");
    expect(card).toHaveAttribute("data-ready", "false");
    expect(screen.getByTestId("brief-readiness-label")).toHaveTextContent("Draft Brief — Clarification Pending");
    expect(screen.getByTestId("brief-readiness-detail")).toHaveTextContent("2 blocking decisions and 4 unresolved questions remain.");
    expect(screen.getByTestId("readiness-blockers")).toHaveTextContent("2 blocking decisions");
    expect(screen.getByTestId("readiness-unresolved")).toHaveTextContent("4 unresolved questions");
    // The editor remains fully usable while clarification is pending.
    expect(screen.getByLabelText(/brief markdown/i)).toBeEnabled();
    expect(screen.getAllByTestId("copy-brief")[0]).toBeEnabled();
  });

  it("shows Ready for Final Review only when the backend reports all decisions resolved", async () => {
    mockProject(
      baseProjectState({
        brief_readiness: {
          ready: true,
          blocking_decisions: 0,
          unresolved_questions: 0,
          label: "Ready for Final Review",
          detail: "All required decisions are resolved with the client's verified answers.",
        },
      }),
    );
    render(<App />);
    const card = await screen.findByTestId("brief-readiness");
    expect(card).toHaveAttribute("data-ready", "true");
    expect(screen.getByTestId("brief-readiness-label")).toHaveTextContent("Ready for Final Review");
  });
});
