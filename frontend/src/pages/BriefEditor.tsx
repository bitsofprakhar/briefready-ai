import { ArrowLeft, Check, Copy, Eye, FilePenLine, RotateCcw, Save, Undo2 } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AnalysisResponse } from "../types/analysis";
import { useCopy } from "../hooks/useCopy";
import { useBriefDraft } from "../hooks/useBriefDraft";
import { PriorityChip } from "../components/PriorityChip";
import { PRIORITY_LABEL, requestFingerprint } from "../utils/format";

interface Props {
  result: AnalysisResponse;
  onBackToAnalysis: () => void;
  onNewRequest: () => void;
}

type Mode = "split" | "edit" | "preview";

export function BriefEditor({ result, onBackToAnalysis, onNewRequest }: Props) {
  const draft = useBriefDraft({
    requestId: requestFingerprint(result.original_request || result.request_id),
    initialTitle: result.brief.title || result.project.title,
    initialMarkdown: result.brief.markdown,
  });
  const { copied, failed, copy } = useCopy();
  const [mode, setMode] = useState<Mode>("split");

  /** Checkbox state is derived from the Markdown itself so ticks are reflected in the copied brief. */
  const isDeliverableChecked = (title: string): boolean => {
    const escaped = title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(`^- \\[[xX]\\] ${escaped}`, "m").test(draft.markdown);
  };

  const toggleDeliverable = (title: string, next: boolean) => {
    const escaped = title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp(`^- \\[[ xX]\\] (${escaped})`, "m");
    if (!re.test(draft.markdown)) return;
    draft.setMarkdown(draft.markdown.replace(re, `- [${next ? "x" : " "}] $1`));
  };

  const pendingDecisions = result.missing_decisions;
  const openQuestions = result.questions;

  const handleCopy = async () => {
    await copy(draft.getCopyableText());
  };

  const savedTime = draft.draftSavedAt
    ? new Date(draft.draftSavedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : null;

  return (
    <div className="mx-auto max-w-page px-4 pb-24 pt-6 sm:px-6 lg:px-10">
      {/* Toolbar */}
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <button type="button" onClick={onBackToAnalysis} className="btn-quiet -ml-2 mb-1.5">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Back to analysis
          </button>
          <h1 className="font-display text-[30px] font-medium leading-tight tracking-tight text-ink">Final brief editor</h1>
          <p className="mt-1 max-w-2xl text-[13.5px] leading-relaxed text-ink-soft">
            Edit the document in Markdown. The preview and everything you copy use your latest edits — nothing unconfirmed is presented as
            agreed scope.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-lg border border-line bg-paper-raised p-0.5 text-[12px]">
            {(["split", "edit", "preview"] as Mode[]).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                aria-pressed={mode === m}
                className={`rounded-md px-2.5 py-1.5 font-medium capitalize transition ${
                  mode === m ? "bg-ink text-paper" : "text-ink-muted hover:text-ink"
                }`}
              >
                {m === "split" ? "Split" : m === "edit" ? "Edit" : "Preview"}
              </button>
            ))}
          </div>
          <button type="button" className="btn-ghost" onClick={draft.saveNow} title="Save a local draft in this browser">
            <Save className="h-4 w-4" aria-hidden="true" /> Save draft
          </button>
          <button type="button" className="btn-primary" onClick={handleCopy} data-testid="copy-brief">
            {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
            {copied ? "Copied brief" : "Copy brief"}
          </button>
        </div>
      </div>

      {/* Status strip */}
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-lg border border-line bg-paper-raised px-3.5 py-2 text-[12px] text-ink-muted">
        <span className="inline-flex items-center gap-1.5">
          <FilePenLine className="h-3.5 w-3.5" aria-hidden="true" />
          {draft.isEdited ? <span className="font-medium text-amber">Edited — copy and preview use your version</span> : "Original generated brief"}
        </span>
        {draft.hasSavedDraft && savedTime && (
          <span>
            Local draft saved at <span className="font-mono text-[11.5px]">{savedTime}</span>
          </span>
        )}
        {draft.isEdited && (
          <button type="button" className="btn-quiet ml-auto text-brick" onClick={draft.resetToOriginal} title="Discard edits and restore the original generated brief">
            <Undo2 className="h-3.5 w-3.5" aria-hidden="true" /> Reset to generated
          </button>
        )}
      </div>

      {draft.restoredNotice && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-teal/30 bg-teal-soft px-3.5 py-2 text-[12.5px] text-teal-deep">
          <span className="inline-flex items-center gap-1.5">
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Your saved draft from this browser was restored.
          </span>
          <button type="button" className="btn-quiet text-teal-deep" onClick={draft.dismissRestoredNotice}>
            Dismiss
          </button>
        </div>
      )}

      {failed && (
        <div role="alert" className="mb-4 rounded-lg border border-brick-line bg-brick-soft px-3.5 py-2 text-[12.5px] text-brick">
          Your browser blocked clipboard access. Open the Edit or Preview tab, select the text and copy it manually.
        </div>
      )}

      {/* Editor + preview */}
      <div className={`grid gap-5 ${mode === "split" ? "lg:grid-cols-2" : "grid-cols-1"}`}>
        {mode !== "preview" && (
          <section className="paper-card overflow-hidden" aria-label="Brief editor">
            <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
              <span className="eyebrow">Markdown source</span>
              <span className="font-mono text-[11px] text-ink-faint">{draft.markdown.split(/\r?\n/).length} lines</span>
            </div>
            <div className="border-b border-line px-4 py-2.5">
              <label htmlFor="brief-title" className="eyebrow mb-1 block">
                Document title
              </label>
              <input
                id="brief-title"
                value={draft.title}
                onChange={(e) => draft.setTitle(e.target.value)}
                className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 font-display text-[18px] text-ink focus:border-teal focus:outline-none"
                placeholder="Project title"
              />
            </div>
            <textarea
              aria-label="Brief markdown"
              value={draft.markdown}
              onChange={(e) => draft.setMarkdown(e.target.value)}
              spellCheck={false}
              className="thin-scroll block h-[62vh] min-h-[420px] w-full resize-y border-0 bg-paper-raised px-4 py-3 font-mono text-[12.5px] leading-[1.7] text-ink focus:outline-none focus:ring-0"
            />
          </section>
        )}

        {mode !== "edit" && (
          <section className="paper-card overflow-hidden" aria-label="Brief preview">
            <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
              <span className="eyebrow inline-flex items-center gap-1.5">
                <Eye className="h-3.5 w-3.5" aria-hidden="true" /> Document preview
              </span>
              <span className="text-[11px] text-ink-faint">Updates as you type</span>
            </div>
            <div className="thin-scroll h-[62vh] min-h-[420px] overflow-y-auto px-6 py-5 sm:px-8" data-testid="brief-preview">
              <div className="brief-doc">
                <h1>{draft.title.trim() || result.brief.title}</h1>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{draft.markdown.replace(/^#\s+.*(\r?\n)+/, "")}</ReactMarkdown>
              </div>
            </div>
          </section>
        )}
      </div>

      {/* Deliverables checklist (interactive ticks, reflected in copy) */}
      {result.deliverables.length > 0 && (
        <section className="mt-8" aria-labelledby="sec-deliverables">
          <div className="mb-3 flex items-baseline justify-between gap-3">
            <h2 id="sec-deliverables" className="font-display text-[21px] text-ink">
              Deliverables checklist
            </h2>
            <span className="text-[12px] text-ink-muted">Confirmed scope only · {result.deliverables.length} item{result.deliverables.length === 1 ? "" : "s"}</span>
          </div>
          <ul className="paper-card divide-y divide-line" data-testid="deliverables-list">
            {result.deliverables.map((d) => {
              const isChecked = isDeliverableChecked(d.title);
              return (
                <li key={d.id}>
                  <label className="flex cursor-pointer items-start gap-3 px-4 py-3">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={(e) => toggleDeliverable(d.title, e.target.checked)}
                      className="mt-1 h-4 w-4 accent-teal"
                    />
                    <span className="min-w-0 flex-1">
                      <span className={`block text-[14px] font-medium ${isChecked ? "text-ink-muted line-through" : "text-ink"}`}>{d.title}</span>
                      {d.description && <span className="mt-0.5 block text-[12.5px] text-ink-muted">{d.description}</span>}
                      {d.source_requirement_ids.length > 0 && (
                        <span className="mt-1 block font-mono text-[11px] text-ink-faint">from {d.source_requirement_ids.join(", ")}</span>
                      )}
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-[11.5px] text-ink-muted">
            Ticking an item updates the checklist in the Markdown document, so the copied brief reflects it.
          </p>
        </section>
      )}

      {/* Pending decisions + questions */}
      <div className="mt-8 grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="sec-pending" data-testid="pending-decisions">
          <h2 id="sec-pending" className="mb-3 font-display text-[21px] text-ink">
            Pending decisions
          </h2>
          {pendingDecisions.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line-strong bg-paper-raised/60 px-4 py-4 text-[13px] text-ink-muted">
              No standard decisions are missing for this project type.
            </p>
          ) : (
            <ul className="space-y-2">
              {pendingDecisions.map((m) => (
                <li key={m.id} className="rounded-xl border border-line bg-paper-raised px-4 py-3">
                  <div className="flex items-center gap-2">
                    <PriorityChip priority={m.priority} />
                    <span className="text-[13.5px] font-semibold text-ink">{m.title}</span>
                  </div>
                  <p className="mt-1 text-[12.5px] leading-relaxed text-ink-soft">{m.description}</p>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="sec-open-questions" data-testid="open-questions">
          <h2 id="sec-open-questions" className="mb-3 font-display text-[21px] text-ink">
            Open questions
          </h2>
          {openQuestions.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line-strong bg-paper-raised/60 px-4 py-4 text-[13px] text-ink-muted">
              No clarification questions were generated for this request.
            </p>
          ) : (
            <ol className="space-y-2">
              {openQuestions.map((q, i) => (
                <li key={q.id} className="rounded-xl border border-line bg-paper-raised px-4 py-3">
                  <div className="flex items-center gap-2 text-[11px]">
                    <span className="font-mono text-ink-faint">{String(i + 1).padStart(2, "0")}</span>
                    <span className="font-semibold uppercase tracking-[0.08em] text-ink-muted">{PRIORITY_LABEL[q.priority]}</span>
                  </div>
                  <p className="mt-1 text-[13.5px] leading-snug text-ink">{q.question}</p>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      <div className="mt-10 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
        <button type="button" className="btn-ghost" onClick={onNewRequest}>
          Analyse another request
        </button>
        <button type="button" className="btn-primary" onClick={handleCopy}>
          {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
          {copied ? "Copied brief" : "Copy brief"}
        </button>
      </div>
    </div>
  );
}
