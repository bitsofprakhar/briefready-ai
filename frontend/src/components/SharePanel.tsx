import {
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Link2,
  ListChecks,
  Lock,
  Mail,
  MessageCircle,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
  ShieldOff,
  Users,
} from "lucide-react";
import { useState } from "react";
import type { ClarificationRoundInfo, ProjectQuestion, ShareTokenInfo } from "../types/analysis";
import { closeRound, createRound, revokeShareToken, rotateShareToken } from "../services/api";
import { useCopy } from "../hooks/useCopy";
import { PRIORITY_LABEL } from "../utils/format";
import { expiryLabel } from "../utils/expiry";
import { Notice, Pill, Spinner, type Tone } from "./ui";

const STATUS_LABEL: Record<string, string> = {
  pending: "Not shared",
  shared: "Waiting for client answers",
  answered: "Answers received — revalidating",
  under_review: "Under review",
  resolved: "Resolved",
  needs_further_clarification: "Needs further clarification",
  withdrawn: "Withdrawn",
  open: "Open",
  closed: "Closed",
  cancelled: "Cancelled",
  superseded: "Superseded by a later round",
};

const STATUS_TONE: Record<string, Tone> = {
  pending: "neutral",
  shared: "slate",
  answered: "amber",
  under_review: "amber",
  resolved: "teal",
  needs_further_clarification: "brick",
  withdrawn: "neutral",
  open: "teal",
  closed: "neutral",
  cancelled: "neutral",
  superseded: "neutral",
};

const PRIORITY_TONE: Record<string, Tone> = { blocker: "brick", high: "amber", medium: "slate" };

const WORKFLOW_STEPS = [
  {
    title: "Select clarification questions",
    detail: "Tick the questions in the list below. Blockers and high-priority questions are pre-selected.",
    Icon: ListChecks,
  },
  {
    title: "Generate and share a secure link",
    detail: "Create a private, expiring link, then send it to your client via WhatsApp or email.",
    Icon: Link2,
  },
  {
    title: "Receive client answers automatically",
    detail: "No client account is needed. Answers appear here and trigger requirement revalidation.",
    Icon: MessageSquareText,
  },
] as const;

const LIVE_STEPS = ["Waiting for answers", "Answers received", "Revalidating", "Resolved", "Brief updated"] as const;

type StageKey = "awaiting" | "partial" | "received" | "revalidating" | "resolved" | "brief_updated" | "closed";

interface StageInfo {
  key: StageKey;
  label: string;
  detail: string;
  tone: Tone;
  stepIndex: number;
}

interface LiveFlags {
  revalidating: boolean;
  analysisVersion: number;
  pendingBriefVersion: number | null;
}

const AWAITING_STAGE: StageInfo = {
  key: "awaiting",
  label: "Waiting for client answers",
  detail: "Your client can answer without an account. Answers appear here automatically — no refresh needed.",
  tone: "slate",
  stepIndex: 0,
};

/** Derives a single, plain-language collaboration status from existing project state only. */
function answeredCount(round: ClarificationRoundInfo): number {
  return round.questions.filter(
    (q) => q.answer_text || ["answered", "under_review", "resolved", "needs_further_clarification", "superseded"].includes(q.status),
  ).length;
}

function stageForRound(round: ClarificationRoundInfo, flags: LiveFlags): StageInfo {
  const total = round.questions.length;
  const answered = answeredCount(round);
  const resolved = round.questions.filter((q) => q.status === "resolved").length;
  const needsFollowUp = round.questions.filter((q) => q.status === "needs_further_clarification").length;
  const revalidated = flags.analysisVersion > 1 && !flags.revalidating;

  if (flags.revalidating) {
    return {
      key: "revalidating",
      label: "Requirement revalidation running",
      detail: `Responses received: ${answered}/${total}. Client answers are being checked against the original request and added as new evidence. This page updates automatically.`,
      tone: "amber",
      stepIndex: 2,
    };
  }
  if (total > 0 && resolved === total) {
    if (flags.pendingBriefVersion !== null) {
      return {
        key: "brief_updated",
        label: "Clarifications resolved — brief updated",
        detail: `A regenerated brief (v${flags.pendingBriefVersion}) is ready to review in the brief editor.`,
        tone: "teal",
        stepIndex: 4,
      };
    }
    if (revalidated) {
      return {
        key: "brief_updated",
        label: "Clarifications resolved — brief updated",
        detail: "Requirements were revalidated from the client's answers and the project brief was regenerated.",
        tone: "teal",
        stepIndex: 4,
      };
    }
    return {
      key: "resolved",
      label: "Clarifications resolved",
      detail: "Every shared question has been resolved with the client's answers.",
      tone: "teal",
      stepIndex: 3,
    };
  }
  if (answered === 0) {
    if (round.status !== "open") {
      return { key: "closed", label: "Round closed", detail: "This round is no longer accepting answers.", tone: "neutral", stepIndex: -1 };
    }
    return AWAITING_STAGE;
  }
  if (answered < total) {
    return {
      key: "partial",
      label: "Partially answered",
      detail: `Responses received: ${answered}/${total} · Questions resolved: ${resolved}/${total}. The remaining answers will appear here automatically.${
        revalidated ? " Answers received so far have been added as evidence and revalidated." : ""
      }`,
      tone: "amber",
      stepIndex: 1,
    };
  }
  const superseded = round.questions.filter((q) => q.status === "superseded").length;
  if (total > 0 && superseded === total) {
    return {
      key: "closed",
      label: "Superseded by a later clarification round",
      detail: "A later round provides the current answers for these questions. Earlier answers stay in history and are never overwritten.",
      tone: "neutral",
      stepIndex: -1,
    };
  }
  if (needsFollowUp > 0) {
    return {
      key: "received",
      label: "All responses received — further clarification required",
      detail: `Responses received: ${answered}/${total} · Questions resolved: ${resolved}/${total}. ${needsFollowUp} answer${needsFollowUp === 1 ? "" : "s"} need further clarification. Select those questions for a new round.`,
      tone: "brick",
      stepIndex: revalidated ? 2 : 1,
    };
  }
  return {
    key: "received",
    label: "All responses received — awaiting resolution",
    detail: `Responses received: ${answered}/${total} · Questions resolved: ${resolved}/${total}.${
      revalidated ? " Answers were added as new evidence and requirements were revalidated." : " Requirements are being revalidated automatically."
    }`,
    tone: "amber",
    stepIndex: revalidated ? 2 : 1,
  };
}

function StageGlyph({ stageKey, className = "h-4 w-4" }: { stageKey: StageKey; className?: string }) {
  if (stageKey === "awaiting") return <Clock className={className} aria-hidden="true" />;
  if (stageKey === "partial" || stageKey === "received") return <MessageSquareText className={className} aria-hidden="true" />;
  if (stageKey === "revalidating") return <RefreshCw className={className} aria-hidden="true" />;
  if (stageKey === "closed") return <ShieldOff className={className} aria-hidden="true" />;
  return <CheckCircle2 className={className} aria-hidden="true" />;
}

const STAGE_ACCENT: Record<StageKey, string> = {
  awaiting: "bg-slateblue",
  partial: "bg-amber",
  received: "bg-amber",
  revalidating: "bg-amber",
  resolved: "bg-teal",
  brief_updated: "bg-teal",
  closed: "bg-line-strong",
};

interface Props {
  projectId: string;
  projectTitle?: string;
  questions: ProjectQuestion[];
  selectedIds: Set<string>;
  rounds: ClarificationRoundInfo[];
  tokens: ShareTokenInfo[];
  /** Existing real-time state passed through from the project page (no new statuses). */
  revalidating?: boolean;
  analysisVersion?: number;
  pendingBriefVersion?: number | null;
  onChanged: () => void | Promise<void>;
  onClearSelection: () => void;
}

export function SharePanel({
  projectId,
  projectTitle = "",
  questions,
  selectedIds,
  rounds,
  tokens,
  revalidating = false,
  analysisVersion = 1,
  pendingBriefVersion = null,
  onChanged,
  onClearSelection,
}: Props) {
  const { failed, copy } = useCopy();
  const [expiresDays, setExpiresDays] = useState(7);
  const [contextMessage, setContextMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdLink, setCreatedLink] = useState<string | null>(null);
  const [createdRoundId, setCreatedRoundId] = useState<string | null>(null);
  const [createdExpiresAt, setCreatedExpiresAt] = useState<string | null>(null);
  const [createdTokenCreatedAt, setCreatedTokenCreatedAt] = useState<string | null>(null);
  const [createdValidityDays, setCreatedValidityDays] = useState<number | null>(null);
  const [createdDays, setCreatedDays] = useState(7);
  const [createdMessage, setCreatedMessage] = useState("");
  const [copiedLink, setCopiedLink] = useState(false);

  const selected = questions.filter((q) => selectedIds.has(q.id));
  const selectedByPriority = {
    blocker: selected.filter((q) => q.priority === "blocker").length,
    high: selected.filter((q) => q.priority === "high").length,
    other: selected.filter((q) => q.priority !== "blocker" && q.priority !== "high").length,
  };

  const latestRound = rounds.reduce<ClarificationRoundInfo | null>((latest, r) => (!latest || r.round_number > latest.round_number ? r : latest), null);
  const answeredTotal = rounds.reduce(
    (n, r) => n + r.questions.filter((q) => q.answer_text || ["answered", "under_review", "resolved"].includes(q.status)).length,
    0,
  );
  const hasRounds = rounds.length > 0;
  const stepStates: Array<"done" | "current" | "upcoming"> = [
    selected.length > 0 || hasRounds ? "done" : "current",
    hasRounds ? "done" : selected.length > 0 ? "current" : "upcoming",
    answeredTotal > 0 ? "done" : hasRounds ? "current" : "upcoming",
  ];

  const flags: LiveFlags = { revalidating, analysisVersion, pendingBriefVersion };
  const liveStage = latestRound ? stageForRound(latestRound, flags) : null;
  const createdRound = (createdRoundId && rounds.find((r) => r.id === createdRoundId)) || latestRound;
  const createdStage = createdRound ? stageForRound(createdRound, flags) : AWAITING_STAGE;
  const createdAnswered = createdRound
    ? createdRound.questions.filter((q) => q.answer_text || ["answered", "under_review", "resolved"].includes(q.status)).length
    : 0;
  const createdTotal = createdRound ? createdRound.questions.length : 0;

  const share = async () => {
    if (selected.length === 0) {
      setError("Select at least one question to share with the client.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const message = contextMessage.trim();
      const round = await createRound(projectId, {
        question_ids: selected.map((q) => q.id),
        expires_in_days: expiresDays,
        context_message: message,
      });
      setCreatedLink(round.share_url || "");
      setCreatedRoundId(round.id);
      setCreatedExpiresAt(round.share_tokens?.[0]?.expires_at ?? null);
      setCreatedTokenCreatedAt(round.share_tokens?.[0]?.created_at ?? null);
      setCreatedValidityDays(round.share_tokens?.[0]?.validity_days ?? expiresDays);
      setCreatedDays(expiresDays);
      setCreatedMessage(message);
      setCopiedLink(false);
      setContextMessage("");
      onClearSelection();
      await onChanged();
    } catch (err) {
      setError((err as Error).message || "Could not create the clarification link.");
    } finally {
      setBusy(false);
    }
  };

  const copyLink = async (url: string) => {
    const ok = await copy(url);
    if (ok) {
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2000);
    }
  };

  const revoke = async (tokenId: string) => {
    setError(null);
    try {
      await revokeShareToken(projectId, tokenId);
      if (createdRoundId) {
        const round = rounds.find((r) => r.id === createdRoundId);
        const active = round?.share_tokens.some((t) => t.id !== tokenId && t.active);
        if (!active) {
          setCreatedLink(null);
          setCreatedExpiresAt(null);
        }
      }
      await onChanged();
    } catch (err) {
      setError((err as Error).message || "Could not revoke the link.");
    }
  };

  const rotate = async (tokenId: string) => {
    setError(null);
    try {
      const rotated = await rotateShareToken(projectId, tokenId);
      setCreatedLink(rotated.share_url);
      setCreatedExpiresAt(rotated.expires_at ?? null);
      setCreatedTokenCreatedAt(rotated.created_at ?? null);
      setCreatedValidityDays(rotated.validity_days ?? null);
      setCopiedLink(false);
      await onChanged();
    } catch (err) {
      setError((err as Error).message || "Could not replace the link.");
    }
  };

  const close = async (roundId: string) => {
    setError(null);
    try {
      await closeRound(projectId, roundId);
      await onChanged();
    } catch (err) {
      setError((err as Error).message || "Could not close the round.");
    }
  };

  const activeTokenByRound = new Map<string, ShareTokenInfo>();
  for (const t of tokens) {
    if (t.active) activeTokenByRound.set(t.round_id, t);
  }

  // Share actions use plain browser links only — the link is never sent automatically.
  const absoluteLink = createdLink
    ? /^https?:\/\//i.test(createdLink)
      ? createdLink
      : `${window.location.origin}${createdLink.startsWith("/") ? "" : "/"}${createdLink}`
    : "";
  const shareBody = createdLink
    ? [createdMessage, `Please answer these clarification questions for ${projectTitle || "your project"}:`, absoluteLink].filter(Boolean).join("\n\n")
    : "";
  const whatsappHref = `https://wa.me/?text=${encodeURIComponent(shareBody)}`;
  const emailHref = `mailto:?subject=${encodeURIComponent(`Clarification questions for ${projectTitle || "your project"}`)}&body=${encodeURIComponent(shareBody)}`;
  const createdExpiryText = createdExpiresAt
    ? `Link ${expiryLabel(createdExpiresAt, { createdAt: createdTokenCreatedAt, validityDays: createdValidityDays })}`
    : `Link expires in ${createdDays} day${createdDays === 1 ? "" : "s"}`;

  return (
    <div className="border-b border-line bg-paper-sunk/40 px-5 py-5 sm:px-6 sm:py-6" data-testid="share-panel">
      <section aria-labelledby="clarification-workspace-title" className="space-y-4">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-teal-line bg-teal-soft text-teal-deep">
              <Users className="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <div className="eyebrow mb-1">Client collaboration</div>
              <h3 id="clarification-workspace-title" className="font-display text-[24px] leading-tight text-ink sm:text-[26px]">
                Client Clarification Workspace
              </h3>
              <p className="mt-1.5 max-w-2xl text-[13.5px] leading-relaxed text-ink-soft">
                Select the questions you want answered, create a secure link, and receive your client's answers here automatically as new
                evidence.
              </p>
            </div>
          </div>
          <span
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-paper-raised px-3 py-1.5 text-[12.5px] font-semibold text-ink-soft"
            data-testid="selected-question-count"
          >
            <span className={`h-1.5 w-1.5 rounded-full ${selected.length > 0 ? "bg-teal" : "bg-line-strong"}`} aria-hidden="true" />
            {selected.length} selected
          </span>
        </div>

        {questions.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line-strong bg-paper px-4 py-4" data-testid="clarification-empty">
            <p className="flex items-center gap-2 text-[13.5px] font-medium text-ink">
              <MessageSquareText className="h-4 w-4 text-teal" aria-hidden="true" /> No clarification questions to share
            </p>
            <p className="mt-1 max-w-xl text-[12.5px] leading-relaxed text-ink-muted">
              The request was specific enough that no clarification questions were generated. You can still edit the brief to add your own
              notes.
            </p>
          </div>
        ) : (
          <>
            {/* Three-step workflow */}
            <ol className="grid gap-2.5 sm:grid-cols-3" data-testid="clarification-steps" aria-label="How client clarification works">
              {WORKFLOW_STEPS.map((step, i) => {
                const state = stepStates[i];
                const { Icon } = step;
                return (
                  <li
                    key={step.title}
                    className={`flex h-full items-start gap-2.5 rounded-xl border px-3 py-3 ${
                      state === "current"
                        ? "border-teal-line bg-teal-soft/55"
                        : state === "done"
                          ? "border-line bg-paper-raised"
                          : "border-line bg-paper-raised/70"
                    }`}
                    data-step-state={state}
                  >
                    <span
                      className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold ${
                        state === "done"
                          ? "border-teal-line bg-teal-soft text-teal-deep"
                          : state === "current"
                            ? "border-ink bg-ink text-paper"
                            : "border-line bg-paper text-ink-muted"
                      }`}
                      aria-hidden="true"
                    >
                      {state === "done" ? <Check className="h-3.5 w-3.5" /> : i + 1}
                    </span>
                    <span className="min-w-0">
                      <span className="flex items-center gap-1.5 text-[13px] font-semibold leading-snug text-ink">
                        <Icon className="h-3.5 w-3.5 shrink-0 text-teal-deep" aria-hidden="true" />
                        {step.title}
                      </span>
                      <span className="mt-1 block text-[12px] leading-relaxed text-ink-muted">{step.detail}</span>
                    </span>
                  </li>
                );
              })}
            </ol>

            {/* Selection summary — counts come from the real selection state */}
            <div className="flex flex-wrap items-center gap-1.5" data-testid="selection-breakdown">
              <span className="text-[12.5px] font-medium text-ink-soft">Selected for the client:</span>
              {selected.length === 0 ? (
                <span className="text-[12.5px] text-ink-muted">no questions selected yet</span>
              ) : (
                <>
                  {selectedByPriority.blocker > 0 && (
                    <Pill tone="brick" data-testid="selected-blocker-count">
                      {selectedByPriority.blocker} blocker{selectedByPriority.blocker === 1 ? "" : "s"} selected
                    </Pill>
                  )}
                  {selectedByPriority.high > 0 && (
                    <Pill tone="amber" data-testid="selected-high-count">
                      {selectedByPriority.high} high-priority selected
                    </Pill>
                  )}
                  {selectedByPriority.other > 0 && (
                    <Pill tone="slate" data-testid="selected-other-count">
                      {selectedByPriority.other} other selected
                    </Pill>
                  )}
                </>
              )}
            </div>

            {/* Form */}
            <div className="rounded-xl border border-line bg-paper-raised p-4 sm:p-5">
              <div className="grid gap-3 sm:grid-cols-[1fr_170px]">
                <label className="block">
                  <span className="field-label">Short message for your client (optional)</span>
                  <input
                    type="text"
                    value={contextMessage}
                    maxLength={300}
                    onChange={(e) => setContextMessage(e.target.value)}
                    placeholder="e.g. Please confirm these details so we can finalise your scope."
                    className="field"
                  />
                </label>
                <label className="block">
                  <span className="field-label">Link expires in</span>
                  <select value={expiresDays} onChange={(e) => setExpiresDays(Number(e.target.value))} className="field">
                    <option value={1}>1 day</option>
                    <option value={3}>3 days</option>
                    <option value={7}>7 days</option>
                    <option value={14}>14 days</option>
                    <option value={30}>30 days</option>
                  </select>
                </label>
              </div>

              {error && (
                <Notice tone="error" className="mt-3">
                  {error}
                </Notice>
              )}

              <div className="mt-3.5">
                <p className="max-w-2xl text-[13px] leading-relaxed text-ink-soft">
                  Generate a secure link and share it with your client via WhatsApp or email. No client account is required. Answers
                  automatically appear in your workspace.
                </p>
                <div className="mt-2.5 flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                  <button
                    type="button"
                    className="btn-primary btn-lg w-full shadow-lift sm:w-auto"
                    onClick={() => void share()}
                    disabled={busy || selected.length === 0}
                    data-testid="share-with-client"
                  >
                    {busy ? <Spinner className="h-4 w-4" /> : <Link2 className="h-4 w-4" aria-hidden="true" />}{" "}
                    {busy ? "Generating link…" : "Generate Client Clarification Link"}
                  </button>
                  {selected.length === 0 && (
                    <span className="text-[12.5px] text-ink-muted">Select at least one question in the list below to enable link generation.</span>
                  )}
                </div>
                <p className="mt-2 flex items-start gap-1.5 text-[12px] leading-relaxed text-ink-muted" data-testid="share-not-sent-note">
                  <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
                  <span>Generating a link does not send a message automatically — you choose how to share it once it is ready.</span>
                </p>
              </div>
            </div>

            {/* Generated-link experience */}
            {createdLink && (
              <div className="relative overflow-hidden rounded-xl border border-teal-line bg-teal-soft/65 p-4 pl-5 shadow-sheet sm:p-5 sm:pl-6" data-testid="created-link" role="status" aria-live="polite">
                <span className="absolute inset-y-0 left-0 w-[3px] bg-teal" aria-hidden="true" />
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-teal-line bg-paper text-teal-deep">
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div className="min-w-0">
                      <h4 className="font-display text-[21px] leading-tight text-ink">Your client clarification link is ready.</h4>
                      <p className="mt-1 text-[13px] leading-relaxed text-ink-soft">
                        Copy the link or share it directly. Nothing has been sent automatically.
                      </p>
                    </div>
                  </div>
                  <Pill tone={createdStage.tone} data-testid="created-link-status">
                    {createdStage.label}
                  </Pill>
                </div>

                <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
                  <code
                    className="min-w-0 flex-1 break-all rounded-lg border border-teal-line bg-paper px-2.5 py-2 font-mono text-[12px] text-ink"
                    data-testid="share-link-url"
                  >
                    {createdLink}
                  </code>
                  <button
                    type="button"
                    className="btn-primary btn-lg w-full shrink-0 sm:w-auto"
                    onClick={() => void copyLink(createdLink)}
                    data-testid="copy-share-link"
                  >
                    {copiedLink ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
                    {copiedLink ? "Copied link" : "Copy Link"}
                  </button>
                </div>

                <div className="mt-2.5 flex flex-col gap-2 sm:flex-row sm:flex-wrap" data-testid="share-actions">
                  <a
                    className="btn-ghost btn-sm justify-center"
                    href={whatsappHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid="share-whatsapp"
                  >
                    <MessageCircle className="h-4 w-4" aria-hidden="true" /> Share via WhatsApp
                  </a>
                  <a className="btn-ghost btn-sm justify-center" href={emailHref} data-testid="share-email">
                    <Mail className="h-4 w-4" aria-hidden="true" /> Share via Email
                  </a>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11.5px] text-ink-muted">
                  <span className="inline-flex items-center gap-1.5" data-testid="share-expiry">
                    <Clock className="h-3.5 w-3.5" aria-hidden="true" /> {createdExpiryText}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Lock className="h-3.5 w-3.5" aria-hidden="true" /> No client account required
                  </span>
                  {createdTotal > 0 && (
                    <span className="inline-flex items-center gap-1.5" data-testid="created-link-progress">
                      <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" /> Responses {createdAnswered}/{createdTotal} · Resolved{" "}
                      {createdRound?.questions.filter((q) => q.status === "resolved").length ?? 0}/{createdTotal}
                    </span>
                  )}
                </div>
                <p className="mt-1.5 text-[11.5px] leading-relaxed text-ink-muted" data-testid="created-link-waiting">
                  {createdStage.detail}
                </p>
                <p className="mt-1.5 text-[11.5px] leading-relaxed text-ink-muted">
                  For your security this full link is shown only now — the server stores only a hash. If you lose it, replace the link below.
                </p>
                {failed && <p className="mt-1 text-[12px] text-brick">Your browser blocked clipboard access. Select the link text and copy it manually.</p>}
              </div>
            )}

            {/* Live collaboration status — derived from existing state and real-time updates */}
            {latestRound && liveStage && (
              <div
                className="relative overflow-hidden rounded-xl border border-line bg-paper-raised px-4 py-4 pl-5 shadow-sheet sm:pl-6"
                data-testid="collaboration-status"
                data-stage={liveStage.key}
                role="status"
                aria-live="polite"
              >
                <span className={`absolute inset-y-0 left-0 w-[3px] ${STAGE_ACCENT[liveStage.key]}`} aria-hidden="true" />
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-teal-line bg-teal-soft text-teal-deep">
                      <StageGlyph stageKey={liveStage.key} className="h-4 w-4" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[14px] font-semibold text-ink" data-testid="collaboration-status-label">
                          {liveStage.label}
                        </span>
                        <Pill tone={liveStage.tone}>{STATUS_LABEL[latestRound.status] ?? latestRound.status}</Pill>
                      </div>
                      <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-soft" data-testid="collaboration-status-detail">
                        {liveStage.detail}
                      </p>
                    </div>
                  </div>
                  <span className="text-[12px] font-medium text-ink-muted">Round {latestRound.round_number}</span>
                </div>

                <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[12px]" data-testid="collaboration-progress">
                  <span className="rounded-md border border-line bg-paper px-2 py-0.5 text-ink-soft">
                    Responses received: <strong className="tabular-nums text-ink">{answeredCount(latestRound)}/{latestRound.questions.length}</strong>
                  </span>
                  <span
                    className={`rounded-md border px-2 py-0.5 ${
                      latestRound.questions.length > 0 && latestRound.questions.every((q) => q.status === "resolved")
                        ? "border-teal-line bg-teal-soft text-teal-deep"
                        : "border-line bg-paper text-ink-soft"
                    }`}
                  >
                    Questions resolved: <strong className="tabular-nums">{latestRound.questions.filter((q) => q.status === "resolved").length}/{latestRound.questions.length}</strong>
                  </span>
                  <span className="text-ink-muted">{liveStage.label}</span>
                </div>

                <div className="mt-3">
                  <ol className="flex flex-wrap items-center gap-1.5 text-[11px]" aria-label="Clarification progress">
                    {LIVE_STEPS.map((step, i) => {
                      const done = liveStage.stepIndex >= 0 && i < liveStage.stepIndex;
                      const current = i === liveStage.stepIndex;
                      return (
                        <li
                          key={step}
                          aria-current={current ? "step" : undefined}
                          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-medium ${
                            current
                              ? "border-ink bg-ink text-paper"
                              : done
                                ? "border-teal-line bg-teal-soft text-teal-deep"
                                : "border-line bg-paper text-ink-muted"
                          }`}
                        >
                          {done && <Check className="h-3 w-3" aria-hidden="true" />}
                          {step}
                        </li>
                      );
                    })}
                  </ol>
                </div>
              </div>
            )}

            {/* Round history */}
            {rounds.length > 0 && (
              <div className="space-y-3" data-testid="rounds-history">
                <div>
                  <div className="eyebrow">Clarification rounds</div>
                  <p className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                    Each round tracks the questions shared, the client's answers and the revalidation that follows.
                  </p>
                </div>
                {rounds.map((round) => {
                  const activeToken = activeTokenByRound.get(round.id);
                  const shareLink = createdRoundId === round.id ? createdLink : "";
                  const answered = answeredCount(round);
                  const resolved = round.questions.filter((q) => q.status === "resolved").length;
                  const needsFollowUp = round.questions.filter((q) => q.status === "needs_further_clarification").length;
                  const pct = round.questions.length ? Math.round((answered / round.questions.length) * 100) : 0;
                  const resolvedPct = round.questions.length ? Math.round((resolved / round.questions.length) * 100) : 0;
                  const fullyResolved = round.questions.length > 0 && resolved === round.questions.length;
                  return (
                    <div key={round.id} className="rounded-xl border border-line bg-paper px-4 py-3" data-testid={`round-${round.round_number}`}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[13.5px] font-semibold text-ink">Round {round.round_number}</span>
                          <Pill tone={STATUS_TONE[round.status] ?? "neutral"}>{STATUS_LABEL[round.status] ?? round.status}</Pill>
                          <span className="text-[11.5px] text-ink-muted" data-testid={`round-progress-${round.round_number}`}>
                            Responses received: {answered}/{round.questions.length} · Questions resolved: {resolved}/{round.questions.length}
                            {needsFollowUp > 0 ? ` · ${needsFollowUp} need follow-up` : ""}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {round.status === "open" && (
                            <button type="button" className="btn-quiet" onClick={() => void close(round.id)} data-testid={`close-round-${round.round_number}`}>
                              Close round
                            </button>
                          )}
                        </div>
                      </div>

                      <div className="mt-2 flex items-center gap-3" data-testid={`round-bars-${round.round_number}`}>
                        <div className="flex flex-1 flex-col gap-1">
                          <div className="h-1.5 overflow-hidden rounded-full bg-paper-sunk" aria-label={`Responses received ${answered} of ${round.questions.length}`}>
                            <div className={`h-full rounded-full transition-all ${fullyResolved ? "bg-teal" : "bg-slateblue"}`} style={{ width: `${pct}%` }} />
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-paper-sunk" aria-label={`Questions resolved ${resolved} of ${round.questions.length}`}>
                            <div className={`h-full rounded-full transition-all ${fullyResolved ? "bg-teal" : "bg-teal/60"}`} style={{ width: `${resolvedPct}%` }} />
                          </div>
                        </div>
                        <span className="text-[11px] tabular-nums text-ink-muted">{resolvedPct}% resolved</span>
                      </div>

                      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-muted">
                        <span>Created {new Date(round.created_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>
                        {activeToken && <span data-testid={`round-expiry-${round.round_number}`}>· Link {expiryLabel(activeToken.expires_at, { createdAt: activeToken.created_at, validityDays: activeToken.validity_days })}</span>}
                        {!activeToken && round.status === "open" && <span>· No active link</span>}
                      </div>

                      {shareLink && (
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <code className="token min-w-0 flex-1 break-all text-[11.5px]">{shareLink}</code>
                          <button type="button" className="btn-quiet text-teal" onClick={() => void copyLink(shareLink)}>
                            <Copy className="h-3.5 w-3.5" aria-hidden="true" /> Copy
                          </button>
                        </div>
                      )}

                      {activeToken && (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <button type="button" className="btn-quiet text-ink-soft" onClick={() => void rotate(activeToken.id)} title="Issue a new link and invalidate this one">
                            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Replace link
                          </button>
                          <button
                            type="button"
                            className="btn-quiet text-brick hover:bg-brick-soft"
                            onClick={() => void revoke(activeToken.id)}
                            data-testid={`revoke-token-${round.round_number}`}
                          >
                            <ShieldOff className="h-3.5 w-3.5" aria-hidden="true" /> Revoke link
                          </button>
                        </div>
                      )}

                      <ul className="mt-3 space-y-2">
                        {round.questions.map((q) => (
                          <li key={q.id} className="rounded-lg border border-line bg-paper-raised px-3 py-2.5" data-testid={`round-question-${q.question_id}`}>
                            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                              <Pill tone={PRIORITY_TONE[q.priority] ?? "slate"}>{PRIORITY_LABEL[q.priority] ?? q.priority}</Pill>
                              <span data-testid={`round-question-status-${q.question_id}`}>
                                <Pill tone={STATUS_TONE[q.status] ?? "neutral"}>{STATUS_LABEL[q.status] ?? q.status}</Pill>
                              </span>
                            </div>
                            <p className="mt-1.5 text-[13px] font-medium leading-snug text-ink">{q.question}</p>
                            {q.answer_text && (
                              <div
                                className="mt-2 rounded-md border border-teal-line/70 bg-teal-soft/40 px-2.5 py-1.5 text-[12.5px] leading-relaxed text-ink-soft"
                                data-testid={`round-answer-${q.question_id}`}
                              >
                                <span className="font-medium text-teal-deep">Client answer: </span>
                                {q.answer_text}
                              </div>
                            )}
                            {q.resolution_summary && (
                              <p className="mt-1.5 flex items-start gap-1.5 text-[11.5px] leading-relaxed text-ink-muted" data-testid={`round-resolution-${q.question_id}`}>
                                <span
                                  className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                                    q.status === "resolved" ? "bg-teal" : q.status === "needs_further_clarification" ? "bg-brick" : "bg-line-strong"
                                  }`}
                                  aria-hidden="true"
                                />
                                <span>{q.resolution_summary}</span>
                              </p>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
