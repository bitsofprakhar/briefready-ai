import { Check, Copy, Link2, RotateCcw, ShieldOff, Users } from "lucide-react";
import { useState } from "react";
import type { ClarificationRoundInfo, ProjectQuestion, ShareTokenInfo } from "../types/analysis";
import { closeRound, createRound, revokeShareToken, rotateShareToken } from "../services/api";
import { useCopy } from "../hooks/useCopy";
import { PRIORITY_LABEL } from "../utils/format";
import { Notice, Pill, Spinner, type Tone } from "./ui";

const STATUS_LABEL: Record<string, string> = {
  pending: "Not shared",
  shared: "Awaiting client",
  answered: "Answered — revalidating",
  under_review: "Under review",
  resolved: "Resolved",
  needs_further_clarification: "Needs further clarification",
  withdrawn: "Withdrawn",
  open: "Open",
  closed: "Closed",
  cancelled: "Cancelled",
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
};

const PRIORITY_TONE: Record<string, Tone> = { blocker: "brick", high: "amber", medium: "slate" };

interface Props {
  projectId: string;
  questions: ProjectQuestion[];
  selectedIds: Set<string>;
  rounds: ClarificationRoundInfo[];
  tokens: ShareTokenInfo[];
  onChanged: () => void | Promise<void>;
  onClearSelection: () => void;
}

function expiryLabel(iso: string): string {
  const d = new Date(iso);
  const days = Math.ceil((d.getTime() - Date.now()) / 86400000);
  const when = d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  if (days <= 0) return `expires ${when}`;
  return `expires ${when} (${days} day${days === 1 ? "" : "s"})`;
}

export function SharePanel({ projectId, questions, selectedIds, rounds, tokens, onChanged, onClearSelection }: Props) {
  const { failed, copy } = useCopy();
  const [expiresDays, setExpiresDays] = useState(7);
  const [contextMessage, setContextMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdLink, setCreatedLink] = useState<string | null>(null);
  const [createdRoundId, setCreatedRoundId] = useState<string | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);

  const selected = questions.filter((q) => selectedIds.has(q.id));
  const selectedByPriority = {
    blocker: selected.filter((q) => q.priority === "blocker").length,
    high: selected.filter((q) => q.priority === "high").length,
    medium: selected.filter((q) => q.priority === "medium").length,
  };

  const share = async () => {
    if (selected.length === 0) {
      setError("Select at least one question to share with the client.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const round = await createRound(projectId, {
        question_ids: selected.map((q) => q.id),
        expires_in_days: expiresDays,
        context_message: contextMessage.trim(),
      });
      setCreatedLink(round.share_url || "");
      setCreatedRoundId(round.id);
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
        if (!active) setCreatedLink(null);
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

  return (
    <div className="space-y-4 border-b border-line px-5 py-4 sm:px-6" data-testid="share-panel">
      <div className="rounded-xl border border-line bg-paper p-3.5 sm:p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-2.5">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-teal-line bg-teal-soft text-teal-deep">
              <Users className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <div className="text-[13.5px] font-semibold text-ink">Share selected questions with your client</div>
              <p className="mt-0.5 max-w-2xl text-[12.5px] leading-relaxed text-ink-soft">
                Send a secure, expiring link. Your client answers on any device without an account; answers arrive here automatically, become
                new evidence and trigger revalidation.
              </p>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-md border border-line bg-paper-raised px-2 py-1 text-[11.5px] font-medium text-ink-soft" data-testid="selected-question-count">
            <span className={`h-1.5 w-1.5 rounded-full ${selected.length > 0 ? "bg-teal" : "bg-line-strong"}`} aria-hidden="true" />
            {selected.length} selected
          </span>
        </div>

        {selected.length > 0 && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 pl-10.5 sm:pl-[42px]">
            <span className="text-[11.5px] text-ink-muted">Ready to send:</span>
            {selectedByPriority.blocker > 0 && <Pill tone="brick">{selectedByPriority.blocker} blocker</Pill>}
            {selectedByPriority.high > 0 && <Pill tone="amber">{selectedByPriority.high} high</Pill>}
            {selectedByPriority.medium > 0 && <Pill tone="slate">{selectedByPriority.medium} medium</Pill>}
          </div>
        )}

        <div className="mt-3 grid gap-3 sm:grid-cols-[1fr_170px]">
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

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button type="button" className="btn-primary btn-lg" onClick={() => void share()} disabled={busy || selected.length === 0} data-testid="share-with-client">
            {busy ? <Spinner className="h-4 w-4" /> : <Link2 className="h-4 w-4" aria-hidden="true" />} {busy ? "Creating link…" : "Share with client"}
          </button>
          {selected.length === 0 && <span className="text-[12px] text-ink-muted">Tick questions above to enable sharing.</span>}
        </div>
      </div>

      {createdLink && (
        <div className="rounded-xl border border-teal-line bg-teal-soft/60 p-3.5" data-testid="created-link" role="status">
          <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-teal-deep">
            <Check className="h-3.5 w-3.5" aria-hidden="true" /> Clarification link ready — copy it now
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-lg border border-teal-line bg-paper px-2.5 py-2 font-mono text-[12px] text-ink" data-testid="share-link-url">
              {createdLink}
            </code>
            <button type="button" className="btn-primary btn-sm" onClick={() => void copyLink(createdLink)} data-testid="copy-share-link">
              {copiedLink ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
              {copiedLink ? "Copied link" : "Copy link"}
            </button>
          </div>
          <p className="mt-1.5 text-[11.5px] leading-relaxed text-ink-muted">
            For your security this full link is shown only now — the server stores only a hash. If you lose it, replace the link below. Share it
            over WhatsApp, email or any messaging app.
          </p>
          {failed && <p className="mt-1 text-[12px] text-brick">Your browser blocked clipboard access. Select the link text and copy it manually.</p>}
        </div>
      )}

      {rounds.length > 0 && (
        <div className="space-y-3" data-testid="rounds-history">
          <div className="eyebrow">Clarification rounds</div>
          {rounds.map((round) => {
            const activeToken = activeTokenByRound.get(round.id);
            const shareLink = createdRoundId === round.id ? createdLink : "";
            const answered = round.questions.filter((q) => q.answer_text).length;
            const resolved = round.questions.filter((q) => q.status === "resolved").length;
            const needsFollowUp = round.questions.filter((q) => q.status === "needs_further_clarification").length;
            const pct = round.questions.length ? Math.round((answered / round.questions.length) * 100) : 0;
            return (
              <div key={round.id} className="rounded-xl border border-line bg-paper px-4 py-3" data-testid={`round-${round.round_number}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[13.5px] font-semibold text-ink">Round {round.round_number}</span>
                    <Pill tone={STATUS_TONE[round.status] ?? "neutral"}>{STATUS_LABEL[round.status] ?? round.status}</Pill>
                    <span className="text-[11.5px] text-ink-muted">
                      {answered}/{round.questions.length} answered · {resolved} resolved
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

                <div className="mt-2 flex items-center gap-3">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-paper-sunk" aria-hidden="true">
                    <div className="h-full rounded-full bg-teal transition-all" style={{ width: `${pct}%` }} />
                  </div>
                  <span className="text-[11px] tabular-nums text-ink-muted">{pct}%</span>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-muted">
                  <span>Created {new Date(round.created_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>
                  {activeToken && <span>· Link {expiryLabel(activeToken.expires_at)}</span>}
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
                    <button type="button" className="btn-quiet text-brick hover:bg-brick-soft" onClick={() => void revoke(activeToken.id)} data-testid={`revoke-token-${round.round_number}`}>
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
                        <div className="mt-2 rounded-md border border-teal-line/70 bg-teal-soft/40 px-2.5 py-1.5 text-[12.5px] leading-relaxed text-ink-soft" data-testid={`round-answer-${q.question_id}`}>
                          <span className="font-medium text-teal-deep">Client answer: </span>
                          {q.answer_text}
                        </div>
                      )}
                      {q.resolution_summary && (
                        <p className="mt-1.5 flex items-start gap-1.5 text-[11.5px] leading-relaxed text-ink-muted" data-testid={`round-resolution-${q.question_id}`}>
                          <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${q.status === "resolved" ? "bg-teal" : q.status === "needs_further_clarification" ? "bg-brick" : "bg-line-strong"}`} aria-hidden="true" />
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
    </div>
  );
}
