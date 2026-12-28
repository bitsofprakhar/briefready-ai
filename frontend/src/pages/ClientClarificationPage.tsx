import { AlertTriangle, ArrowRight, Check, Clock, Lock, RefreshCw, Send, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getClientRound, submitClientAnswers } from "../services/api";
import { ApiError, type ClientRoundQuestion, type ClientRoundView } from "../types/analysis";
import { PRIORITY_LABEL } from "../utils/format";
import { describeExpiry } from "../utils/expiry";
import { Pill, Spinner, type Tone } from "../components/ui";

interface Props {
  token: string;
}

type PageState = "loading" | "ready" | "submitting" | "error";

const PRIORITY_TONE: Record<string, Tone> = {
  blocker: "brick",
  high: "amber",
  medium: "slate",
};

const SUBMITTED_MESSAGE = "Your answers have been submitted successfully and shared with the freelancer.";
const LOCKED_NOTICE =
  "Submitted answers are locked to preserve project history. If you need to correct an answer, please contact your freelancer to request another clarification round.";

function newIdempotencyKey(): string {
  try {
    if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  } catch {
    // ignore
  }
  return `sub-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/** A submitted answer is locked; only genuinely unanswered questions remain editable. */
function isLocked(q: ClientRoundQuestion): boolean {
  if (q.locked) return true;
  if (q.answer_text && q.answer_text.trim().length > 0) return true;
  return ["answered", "under_review", "resolved", "needs_further_clarification", "superseded"].includes(q.status);
}

function errorCopy(code: string): { title: string; body: string; icon: "expired" | "revoked" | "invalid" | "generic"; hint?: string } {
  switch (code) {
    case "link_expired":
      return {
        title: "This link has expired",
        body: "Clarification links stay open for a limited time so your answers are kept secure.",
        hint: "Ask the person who sent it to share a new link with you — nothing you wrote earlier is lost.",
        icon: "expired",
      };
    case "link_revoked":
      return {
        title: "This link has been withdrawn",
        body: "The person who sent this link has replaced or withdrawn it.",
        hint: "If you still need to share your answers, ask them for a new link.",
        icon: "revoked",
      };
    case "round_closed":
      return {
        title: "These questions are now closed",
        body: "This set of questions is no longer accepting answers.",
        hint: "If something has changed, ask the person who sent it whether a new round is needed.",
        icon: "revoked",
      };
    case "link_invalid":
      return {
        title: "This link is not valid",
        body: "We couldn’t find a question set for this link.",
        hint: "Check that you copied the whole link exactly as it was sent to you.",
        icon: "invalid",
      };
    case "rate_limited":
      return {
        title: "Too many requests",
        body: "Please wait a moment and try again.",
        icon: "generic",
      };
    case "network_error":
      return {
        title: "Connection problem",
        body: "We could not reach the server. Check your internet connection and try again — your answers are still here.",
        icon: "generic",
      };
    default:
      return {
        title: "Something went wrong",
        body: "The page could not be loaded. Please try again in a moment.",
        icon: "generic",
      };
  }
}

export function ClientClarificationPage({ token }: Props) {
  const [state, setState] = useState<PageState>("loading");
  const [round, setRound] = useState<ClientRoundView | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submittedNow, setSubmittedNow] = useState(false);
  const [justSubmittedIds, setJustSubmittedIds] = useState<string[]>([]);
  // One idempotency key per distinct submission payload: retries of the same submission reuse
  // the key; a genuinely new submission (different answers) gets a new key.
  const pendingKeyRef = useRef<{ signature: string; key: string } | null>(null);

  const applyRound = useCallback((data: ClientRoundView) => {
    setRound(data);
    const initial: Record<string, string> = {};
    for (const q of data.questions) {
      // Submitted answers are read-only — they are never placed in the editable draft state.
      initial[q.question_id] = isLocked(q) ? "" : q.answer_text || "";
    }
    setAnswers(initial);
  }, []);

  const load = useCallback(async () => {
    setState("loading");
    setError(null);
    setSubmitError(null);
    try {
      const data = await getClientRound(token);
      applyRound(data);
      setState("ready");
    } catch (err) {
      if (err instanceof ApiError) setError(err);
      else setError(new ApiError(0, { code: "network_error", message: "Connection problem.", retryable: true, details: {} }));
      setState("error");
    }
  }, [token, applyRound]);

  useEffect(() => {
    void load();
  }, [load]);

  const questions = useMemo(() => round?.questions ?? [], [round]);
  const editable = useMemo(
    () => questions.filter((q) => !isLocked(q) && q.status !== "withdrawn" && q.status !== "resolved" && q.status !== "superseded"),
    [questions],
  );
  const filled = editable.filter((q) => (answers[q.question_id] || "").trim().length > 0);
  const total = questions.length;
  const submitted = questions.filter((q) => isLocked(q)).length;
  // "Answered" counts locked submitted answers plus draft answers typed on editable questions.
  const answered = Math.min(total, submitted + filled.length);
  const resolved = questions.filter((q) => q.status === "resolved").length;
  const needsFollowUp = questions.filter((q) => q.status === "needs_further_clarification").length;
  const underReview = questions.filter((q) => q.status === "answered" || q.status === "under_review").length;
  const supersededCount = questions.filter((q) => q.status === "superseded").length;
  const fullyResolved = total > 0 && resolved === total;
  const progressPct = total > 0 ? Math.round((answered / total) * 100) : 0;

  const submit = async () => {
    setSubmitError(null);
    const payload = editable
      .map((q) => ({ question_id: q.question_id, answer_text: (answers[q.question_id] || "").trim() }))
      .filter((a) => a.answer_text.length > 0)
      .sort((a, b) => a.question_id.localeCompare(b.question_id));
    if (payload.length === 0) {
      setSubmitError("Enter an answer for at least one unanswered question before submitting.");
      return;
    }
    const signature = JSON.stringify(payload);
    if (!pendingKeyRef.current || pendingKeyRef.current.signature !== signature) {
      pendingKeyRef.current = { signature, key: newIdempotencyKey() };
    }
    const key = pendingKeyRef.current.key;
    const idsSent = payload.map((p) => p.question_id);
    setState("submitting");
    try {
      const res = await submitClientAnswers(token, payload, key);
      pendingKeyRef.current = null;
      applyRound(res.round);
      setJustSubmittedIds(idsSent);
      setSubmittedNow(true);
      setState("ready");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === "link_expired" || err.code === "link_revoked" || err.code === "link_invalid" || err.code === "round_closed") {
          setError(err);
          setState("error");
          return;
        }
        if (err.code === "answer_locked") {
          // Someone (or another tab) already submitted one of these answers. Reload the
          // authoritative state; unsent answers for other questions are kept.
          pendingKeyRef.current = null;
          try {
            const fresh = await getClientRound(token);
            setRound(fresh);
            setAnswers((prev) => {
              const next: Record<string, string> = {};
              for (const q of fresh.questions) {
                if (isLocked(q)) continue;
                if (idsSent.includes(q.question_id) && prev[q.question_id]) next[q.question_id] = prev[q.question_id];
              }
              return next;
            });
            setSubmitError("Some of these answers were already submitted and are now locked. Your other answers are kept — review the remaining questions and send again.");
          } catch {
            setSubmitError("Some of these answers were already submitted and are now locked. Reload the page to see the latest state.");
          }
          setState("ready");
          return;
        }
        if (err.code === "idempotency_conflict" || err.code === "unexpected_response") {
          setSubmitError("Your answers could not be sent because the page was out of date. Reload the latest questions — your unsent answers are kept.");
        } else {
          setSubmitError(err.message || "Your answers could not be sent. Please try again — nothing was lost.");
        }
      } else {
        setSubmitError("Your answers could not be sent. Check your connection and try again — nothing was lost.");
      }
      setState("ready");
    }
  };

  if (state === "loading") {
    return (
      <ClientShell>
        <div className="paper-card overflow-hidden" data-testid="client-loading" role="status" aria-live="polite">
          <div className="flex items-center gap-2.5 border-b border-line px-6 py-4 text-[13.5px] text-ink-soft">
            <Spinner className="h-4 w-4 text-teal" /> Loading the questions…
          </div>
          <div className="space-y-3 px-6 py-5" aria-hidden="true">
            <div className="h-3 w-1/3 animate-pulse rounded-md bg-paper-sunk" />
            <div className="h-3 w-3/4 animate-pulse rounded-md bg-paper-sunk" />
            <div className="h-16 w-full animate-pulse rounded-lg bg-paper-sunk" />
          </div>
        </div>
      </ClientShell>
    );
  }

  if (state === "error" && error) {
    const copy = errorCopy(error.code);
    return (
      <ClientShell>
        <div className="paper-card overflow-hidden" role="alert" data-testid={`client-error-${error.code}`}>
          <div className="flex items-start gap-3 border-b border-line bg-paper px-6 py-6">
            <span className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-line bg-paper-raised text-ink-muted">
              {copy.icon === "expired" ? <Clock className="h-5 w-5" aria-hidden="true" /> : <AlertTriangle className="h-5 w-5" aria-hidden="true" />}
            </span>
            <div>
              <div className="eyebrow mb-1">Clarification link</div>
              <h1 className="font-display text-[24px] leading-tight text-ink sm:text-[28px]">{copy.title}</h1>
            </div>
          </div>
          <div className="px-6 py-5">
            <p className="text-[15px] leading-relaxed text-ink">{copy.body}</p>
            {copy.hint && <p className="mt-2 text-[13.5px] leading-relaxed text-ink-muted">{copy.hint}</p>}
            {error.code === "network_error" && (
              <button type="button" className="btn-primary mt-4" onClick={() => void load()}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" /> Try again
              </button>
            )}
          </div>
          <div className="border-t border-line bg-paper px-6 py-3 text-[12px] text-ink-muted">BriefReady AI · Secure clarification</div>
        </div>
      </ClientShell>
    );
  }

  if (!round) return null;

  const submitting = state === "submitting";
  const expiry = describeExpiry(round.expires_at, { validityDays: round.validity_days ?? null, serverTime: round.server_time ?? null });
  const progressTone = fullyResolved ? "bg-teal" : submitted > 0 ? "bg-amber" : "bg-slateblue";
  const allLocked = total > 0 && editable.length === 0;

  return (
    <ClientShell>
      <div className="space-y-4">
        {/* Header: why you are here + real progress */}
        <header className="paper-card overflow-hidden">
          <div className="border-b border-line px-5 py-5 sm:px-6">
            <div className="eyebrow mb-1.5">Clarification questions · Round {round.round_number}</div>
            <h1 className="font-display text-[26px] leading-tight tracking-tight text-ink sm:text-[32px]">{round.project_title}</h1>
            {round.context_message && (
              <p className="mt-3 rounded-lg border border-teal-line/60 bg-teal-soft/40 px-3.5 py-2.5 text-[14.5px] leading-relaxed text-ink">{round.context_message}</p>
            )}
          </div>
          <div className="px-5 py-4 sm:px-6">
            <p className="text-[13.5px] leading-relaxed text-ink-soft">
              Your freelancer has a few questions before they can confirm the scope of your project. Answer as many as you can — you can send
              answers in parts, and you do not need an account. Specific details (dates, numbers, choices) help more than “not sure”.
              Once submitted, an answer is locked to preserve project history.
            </p>
            <div className="mt-3" data-testid="client-progress">
              <div className="mb-1.5 flex items-center justify-between text-[12px] text-ink-muted">
                <span>
                  {answered} of {total} answered
                </span>
                <span className="tabular-nums">{submitted} of {total} submitted</span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-paper-sunk" role="progressbar" aria-label="Responses submitted" aria-valuemin={0} aria-valuemax={total} aria-valuenow={answered}>
                <div className={`h-full rounded-full transition-all ${progressTone}`} style={{ width: `${progressPct}%` }} />
              </div>
              {total > 0 && submitted > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px]" data-testid="client-resolution-summary">
                  <span className={fullyResolved ? "text-teal-deep" : "text-ink-soft"}>
                    Questions resolved: <strong className="tabular-nums">{resolved}/{total}</strong>
                  </span>
                  {fullyResolved ? (
                    <Pill tone="teal">Fully resolved</Pill>
                  ) : needsFollowUp > 0 ? (
                    <Pill tone="brick">Follow-up required</Pill>
                  ) : underReview > 0 ? (
                    <Pill tone="amber">Under review by your freelancer</Pill>
                  ) : resolved > 0 ? (
                    <Pill tone="amber">Partially resolved</Pill>
                  ) : supersededCount > 0 ? (
                    <Pill tone="neutral">Superseded by a later clarification round</Pill>
                  ) : (
                    <Pill tone="amber">Awaiting review</Pill>
                  )}
                </div>
              )}
            </div>
          </div>
        </header>

        {submittedNow && (
          <div className="paper-card overflow-hidden" data-testid="client-submitted" role="status" aria-live="polite">
            <div className="flex items-start gap-3 border-b border-teal-line bg-teal-soft/60 px-5 py-4 sm:px-6">
              <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-teal-line bg-paper text-teal-deep">
                <Check className="h-4 w-4" aria-hidden="true" />
              </span>
              <div>
                <div className="eyebrow mb-0.5 !text-teal-deep">Answers sent</div>
                <p className="text-[14.5px] leading-relaxed text-ink">{SUBMITTED_MESSAGE}</p>
              </div>
            </div>
            <div className="flex items-start gap-2 px-5 py-3 text-[12.5px] leading-relaxed text-ink-soft sm:px-6">
              <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
              <span>{LOCKED_NOTICE}</span>
            </div>
          </div>
        )}

        {total === 0 && (
          <div className="paper-card px-6 py-8 text-center">
            <p className="text-[14px] font-medium text-ink">No questions were shared in this round.</p>
            <p className="mt-1 text-[13px] text-ink-muted">The freelancer has not attached any questions to this link yet.</p>
          </div>
        )}

        <ol className="space-y-3">
          {questions.map((q, idx) => {
            const locked = isLocked(q);
            const resolvedQ = q.status === "resolved";
            const withdrawn = q.status === "withdrawn";
            const superseded = q.status === "superseded";
            const readOnly = locked || withdrawn || resolvedQ || superseded;
            const value = locked ? q.answer_text || "" : answers[q.question_id] || "";
            const isFilled = !locked && value.trim().length > 0;
            const justSent = justSubmittedIds.includes(q.question_id);
            const needsFollowUp = q.status === "needs_further_clarification";
            const underReview = q.status === "answered" || q.status === "under_review";
            return (
              <li
                key={q.question_id}
                className={`paper-card overflow-hidden transition ${isFilled ? "border-teal-line" : ""} ${readOnly ? "opacity-95" : ""}`}
                data-testid={`client-question-${idx + 1}`}
                data-locked={locked ? "true" : "false"}
              >
                <div className="px-5 pt-4 sm:px-6">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full border border-line bg-paper font-mono text-[11px] text-ink-muted">{idx + 1}</span>
                    <Pill tone={PRIORITY_TONE[q.priority] ?? "slate"}>{PRIORITY_LABEL[q.priority] ?? q.priority}</Pill>
                    {isFilled && (
                      <Pill tone="teal">
                        <Check className="h-3 w-3" aria-hidden="true" /> Answered
                      </Pill>
                    )}
                    {locked && !resolvedQ && !needsFollowUp && !superseded && (
                      <Pill tone={underReview ? "amber" : "teal"}>
                        <Lock className="h-3 w-3" aria-hidden="true" /> {justSent ? "Submitted" : underReview ? "Submitted — under review" : "Submitted"}
                      </Pill>
                    )}
                    {resolvedQ && <Pill tone="teal">Resolved</Pill>}
                    {needsFollowUp && <Pill tone="brick">Follow-up requested</Pill>}
                    {superseded && <Pill tone="neutral">Superseded by a later round</Pill>}
                    {withdrawn && <Pill tone="neutral">No longer needed</Pill>}
                  </div>
                  <label htmlFor={readOnly ? undefined : `answer-${q.question_id}`} className="block text-[16px] font-medium leading-snug text-ink">
                    {q.question}
                  </label>
                  {q.why_it_matters && (
                    <p className="mt-1.5 text-[13px] leading-relaxed text-ink-muted">
                      <span className="font-medium text-ink-soft">Why this matters: </span>
                      {q.why_it_matters}
                    </p>
                  )}
                  {q.context_quotes.length > 0 && (
                    <div className="mt-2.5 rounded-lg border border-line bg-paper px-3 py-2 text-[13px] italic text-ink-soft">
                      <span className="mb-0.5 block text-[10.5px] font-semibold uppercase not-italic tracking-[0.1em] text-ink-muted">From your earlier message</span>
                      “{q.context_quotes[0].length > 260 ? q.context_quotes[0].slice(0, 257) + "…" : q.context_quotes[0]}”
                    </div>
                  )}
                </div>
                <div className="px-5 pb-4 pt-3 sm:px-6">
                  {locked ? (
                    <div
                      className="rounded-lg border border-teal-line/70 bg-teal-soft/30 px-3.5 py-3 text-[15px] leading-relaxed text-ink"
                      data-testid={`client-submitted-answer-${idx + 1}`}
                      aria-label="Your submitted answer (locked)"
                    >
                      <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-teal-deep">
                        <Lock className="h-3 w-3" aria-hidden="true" /> Your submitted answer · locked
                        {q.answered_at && (
                          <span className="font-normal normal-case tracking-normal text-ink-muted">
                            · {new Date(q.answered_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
                          </span>
                        )}
                      </div>
                      <p className="whitespace-pre-wrap break-words">{value}</p>
                    </div>
                  ) : withdrawn || resolvedQ || superseded ? (
                    <>
                      {value && (
                        <div className="rounded-lg border border-line bg-paper px-3.5 py-3 text-[14.5px] leading-relaxed text-ink-soft whitespace-pre-wrap break-words" data-testid={`client-submitted-answer-${idx + 1}`}>
                          {value}
                        </div>
                      )}
                      <p className="mt-1.5 text-[12.5px] text-ink-muted">
                        {withdrawn ? "No longer needed." : resolvedQ ? "Resolved — thank you." : "Replaced by a later clarification round."}
                      </p>
                    </>
                  ) : (
                    <>
                      <label htmlFor={`answer-${q.question_id}`} className="sr-only">
                        Your answer
                      </label>
                      <textarea
                        id={`answer-${q.question_id}`}
                        value={value}
                        disabled={submitting}
                        onChange={(e) => setAnswers((prev) => ({ ...prev, [q.question_id]: e.target.value }))}
                        rows={3}
                        maxLength={4000}
                        placeholder="Type your answer here…"
                        className="field resize-y bg-paper-raised text-[15px] leading-relaxed"
                        data-testid={`client-answer-${idx + 1}`}
                      />
                      <div className="mt-1 text-right text-[11px] tabular-nums text-ink-faint">{value.length} / 4000</div>
                    </>
                  )}
                  {resolvedQ && q.resolution_summary && (
                    <p className="mt-1.5 flex items-start gap-1.5 text-[12.5px] text-teal-deep" data-testid={`client-resolution-${idx + 1}`}>
                      <Check className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" /> {q.resolution_summary}
                    </p>
                  )}
                  {needsFollowUp && q.resolution_summary && (
                    <p className="mt-1.5 flex items-start gap-1.5 text-[12.5px] text-brick" data-testid={`client-followup-${idx + 1}`}>
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" /> {q.resolution_summary}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>

        {submitError && (
          <div role="alert" className="rounded-lg border border-brick-line bg-brick-soft px-4 py-3 text-[13px] text-brick" data-testid="client-submit-error">
            {submitError}
          </div>
        )}

        {editable.length > 0 && !allLocked && (
          <div className="paper-card flex flex-wrap items-center justify-between gap-3 px-5 py-4 sm:px-6">
            <p className="max-w-md text-[12.5px] leading-relaxed text-ink-muted">
              {submitted > 0
                ? `${submitted} submitted answer${submitted === 1 ? " is" : "s are"} locked. ${
                    filled.length === 0
                      ? `Answer the remaining ${editable.length} question${editable.length === 1 ? "" : "s"} to send them.`
                      : `${filled.length} new answer${filled.length === 1 ? "" : "s"} ready to send. They can be edited before submitting.`
                  }`
                : filled.length === 0
                  ? "Answer at least one question to send your answers."
                  : `${filled.length} answer${filled.length === 1 ? "" : "s"} ready to send. You can still edit before submitting.`}
            </p>
            <button
              type="button"
              className="btn-primary btn-lg w-full sm:w-auto"
              onClick={() => void submit()}
              disabled={submitting || filled.length === 0}
              data-testid="client-submit"
            >
              {submitting ? <Spinner className="h-4 w-4" /> : <Send className="h-4 w-4" aria-hidden="true" />}
              {submitting ? "Sending…" : filled.length > 0 ? `Send ${filled.length} answer${filled.length === 1 ? "" : "s"}` : "Send answers"}
              {!submitting && <ArrowRight className="h-4 w-4" aria-hidden="true" />}
            </button>
          </div>
        )}

        {allLocked && !submittedNow && (
          <div className="paper-card flex items-start gap-2.5 px-5 py-4 text-[13px] leading-relaxed text-ink-soft sm:px-6" data-testid="client-all-submitted">
            <Lock className="mt-0.5 h-4 w-4 shrink-0 text-teal" aria-hidden="true" />
            <span>{LOCKED_NOTICE}</span>
          </div>
        )}

        <p className="flex items-start gap-2 px-1 text-[11.5px] leading-relaxed text-ink-muted">
          <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
          <span data-testid="client-expiry">
            This link is unique to this project and {expiry ? `${expiry.expired ? "expired" : "expires"} on ${expiry.exact}${!expiry.expired && expiry.validityDays ? ` (${expiry.validityDays}-day link · ${expiry.remaining})` : !expiry.expired ? ` (${expiry.remaining})` : ""}` : "has a limited lifetime"}. Do not forward it. Your
            answers are stored with the project and shared only with the person who sent the link.
          </span>
        </p>
      </div>
    </ClientShell>
  );
}

function ClientShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-paper">
      <header className="sticky top-0 z-30 border-b border-line/80 bg-paper/90 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-3xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-ink text-paper">
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" aria-hidden="true">
                <path d="M6 4h8a5 5 0 0 1 0 10h-4v6H6V4zm4 4v2h4a4 4 0 0 0 0-2h-4z" fill="currentColor" />
              </svg>
            </span>
            <span className="font-display text-[17px] font-medium tracking-tight text-ink">BriefReady AI</span>
          </div>
          <span className="hidden items-center gap-1.5 text-xs text-ink-muted sm:inline-flex">
            <ShieldCheck className="h-3.5 w-3.5 text-teal" aria-hidden="true" /> No account needed
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-6 sm:px-6 sm:py-10">{children}</main>
      <footer className="border-t border-line px-4 py-5 text-center text-[11.5px] text-ink-muted">
        BriefReady AI · Clarification page · Your answers become part of the project evidence.
      </footer>
    </div>
  );
}
