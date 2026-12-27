import { Check, Copy, Link2, RotateCcw, ShieldOff } from "lucide-react";
import { useState } from "react";
import type { ClarificationRoundInfo, ProjectQuestion, ShareTokenInfo } from "../types/analysis";
import { closeRound, createRound, revokeShareToken, rotateShareToken } from "../services/api";
import { useCopy } from "../hooks/useCopy";
import { PRIORITY_LABEL } from "../utils/format";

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

const STATUS_TONE: Record<string, string> = {
  pending: "bg-paper-sunk text-ink-muted",
  shared: "bg-slateblue-soft text-slateblue",
  answered: "bg-amber-soft text-amber",
  under_review: "bg-amber-soft text-amber",
  resolved: "bg-teal-soft text-teal-deep",
  needs_further_clarification: "bg-brick-soft text-brick",
  withdrawn: "bg-paper-sunk text-ink-faint",
  open: "bg-teal-soft text-teal-deep",
  closed: "bg-paper-sunk text-ink-muted",
};

interface Props {
  projectId: string;
  questions: ProjectQuestion[];
  selectedIds: Set<string>;
  rounds: ClarificationRoundInfo[];
  tokens: ShareTokenInfo[];
  onChanged: () => void | Promise<void>;
  onClearSelection: () => void;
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
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="eyebrow mb-1">Share with client</div>
          <p className="max-w-2xl text-[13px] leading-relaxed text-ink-soft">
            Send a secure, expiring link so your client can answer the selected questions on any device without creating an account.
            Answers arrive here automatically, become new evidence and trigger revalidation.
          </p>
        </div>
        <span className="rounded-md border border-line bg-paper px-2 py-1 text-[11.5px] font-medium text-ink-soft" data-testid="selected-question-count">
          {selected.length} selected
        </span>
      </div>

      <div className="grid gap-3 sm:grid-cols-[1fr_170px]">
        <label className="block">
          <span className="eyebrow mb-1 block">Short message for your client (optional)</span>
          <input
            type="text"
            value={contextMessage}
            maxLength={300}
            onChange={(e) => setContextMessage(e.target.value)}
            placeholder="e.g. Please confirm these details so we can finalise your scope."
            className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-[13px] text-ink focus:border-teal focus:outline-none"
          />
        </label>
        <label className="block">
          <span className="eyebrow mb-1 block">Link expires in</span>
          <select
            value={expiresDays}
            onChange={(e) => setExpiresDays(Number(e.target.value))}
            className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-[13px] text-ink focus:border-teal focus:outline-none"
          >
            <option value={1}>1 day</option>
            <option value={3}>3 days</option>
            <option value={7}>7 days</option>
            <option value={14}>14 days</option>
            <option value={30}>30 days</option>
          </select>
        </label>
      </div>

      {error && (
        <p role="alert" className="rounded-lg border border-brick-line bg-brick-soft px-3 py-2 text-[12.5px] text-brick">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn-primary" onClick={() => void share()} disabled={busy || selected.length === 0} data-testid="share-with-client">
          <Link2 className="h-4 w-4" aria-hidden="true" /> {busy ? "Creating link…" : "Share with client"}
        </button>
        {selected.length === 0 && <span className="text-[12px] text-ink-muted">Tick questions above to enable sharing.</span>}
      </div>

      {createdLink && (
        <div className="rounded-xl border border-teal/30 bg-teal-soft/60 p-3" data-testid="created-link">
          <div className="eyebrow mb-1 !text-teal-deep">Clarification link ready — copy it now</div>
          <div className="flex flex-wrap items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-lg border border-teal/30 bg-paper px-2.5 py-1.5 font-mono text-[12px] text-ink" data-testid="share-link-url">
              {createdLink}
            </code>
            <button type="button" className="btn-ghost" onClick={() => void copyLink(createdLink)} data-testid="copy-share-link">
              {copiedLink ? <Check className="h-4 w-4 text-teal" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
              {copiedLink ? "Copied link" : "Copy link"}
            </button>
          </div>
          <p className="mt-1.5 text-[11.5px] leading-relaxed text-ink-muted">
            For your security this full link is shown only now — the server stores only a hash. If you lose it, replace the link below.
            Share it over WhatsApp, email or any messaging app.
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
            return (
              <div key={round.id} className="rounded-xl border border-line bg-paper px-4 py-3" data-testid={`round-${round.round_number}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[13.5px] font-semibold text-ink">Round {round.round_number}</span>
                    <span className={`rounded px-1.5 py-0.5 text-[10.5px] font-medium ${STATUS_TONE[round.status] ?? "bg-paper-sunk text-ink-muted"}`}>
                      {STATUS_LABEL[round.status] ?? round.status}
                    </span>
                    <span className="text-[11.5px] text-ink-muted">
                      {answered}/{round.questions.length} answered · created {new Date(round.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {activeToken && (
                      <span className="text-[11px] text-ink-muted">
                        Link active until {new Date(activeToken.expires_at).toLocaleString()}
                      </span>
                    )}
                    {round.status === "open" && (
                      <button type="button" className="btn-quiet" onClick={() => void close(round.id)} data-testid={`close-round-${round.round_number}`}>
                        Close round
                      </button>
                    )}
                  </div>
                </div>

                {shareLink && (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <code className="min-w-0 flex-1 break-all rounded-md border border-line bg-paper-raised px-2 py-1 font-mono text-[11.5px] text-ink">{shareLink}</code>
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
                    <button type="button" className="btn-quiet text-brick" onClick={() => void revoke(activeToken.id)} data-testid={`revoke-token-${round.round_number}`}>
                      <ShieldOff className="h-3.5 w-3.5" aria-hidden="true" /> Revoke link
                    </button>
                  </div>
                )}

                <ul className="mt-3 space-y-2">
                  {round.questions.map((q) => (
                    <li key={q.id} className="rounded-lg border border-line bg-paper-raised px-3 py-2" data-testid={`round-question-${q.question_id}`}>
                      <div className="flex flex-wrap items-center gap-2 text-[11px]">
                        <span className="font-semibold uppercase tracking-[0.06em] text-ink-muted">{PRIORITY_LABEL[q.priority] ?? q.priority}</span>
                        <span className={`rounded px-1.5 py-0.5 font-medium ${STATUS_TONE[q.status] ?? "bg-paper-sunk text-ink-muted"}`} data-testid={`round-question-status-${q.question_id}`}>
                          {STATUS_LABEL[q.status] ?? q.status}
                        </span>
                      </div>
                      <p className="mt-1 text-[13px] font-medium leading-snug text-ink">{q.question}</p>
                      {q.answer_text && (
                        <div className="mt-1.5 rounded-md border border-teal/20 bg-teal-soft/40 px-2.5 py-1.5 text-[12.5px] text-ink-soft" data-testid={`round-answer-${q.question_id}`}>
                          <span className="font-medium text-teal-deep">Client answer: </span>
                          {q.answer_text}
                        </div>
                      )}
                      {q.resolution_summary && (
                        <p className="mt-1 text-[11.5px] leading-relaxed text-ink-muted" data-testid={`round-resolution-${q.question_id}`}>
                          {q.resolution_summary}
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

