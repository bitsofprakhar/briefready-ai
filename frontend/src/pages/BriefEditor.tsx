import { AlertTriangle, ArrowLeft, Check, Clock, Copy, Eye, FilePenLine, RotateCcw, Save, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AnalysisResponseV3, BriefReadiness, BriefVersionInfo, ClarificationProgress } from "../types/analysis";
import { useCopy } from "../hooks/useCopy";
import { useBriefDraft } from "../hooks/useBriefDraft";
import { PriorityChip } from "../components/PriorityChip";
import { ApiError } from "../types/analysis";
import { applyBriefVersion, getBriefVersion, saveBrief } from "../services/api";
import { PRIORITY_LABEL, requestFingerprint } from "../utils/format";
import { Notice, Pill, SectionHeader, Spinner } from "../components/ui";

/** Summarise what a regenerated brief changed relative to the current one (headings/lines). */
function summariseBriefDiff(currentMarkdown: string, nextMarkdown: string): { added: string[]; removed: string[]; unchanged: number } {
  const lines = (md: string) => md.split(/\r?\n/).map((l) => l.trim()).filter((l) => l.length > 2);
  const cur = new Set(lines(currentMarkdown));
  const nxt = lines(nextMarkdown);
  const nxtSet = new Set(nxt);
  const added = nxt.filter((l) => !cur.has(l) && /^[-*#0-9]/.test(l)).slice(0, 8);
  const removed = [...cur].filter((l) => !nxtSet.has(l) && /^[-*#0-9]/.test(l)).slice(0, 8);
  const unchanged = nxt.filter((l) => cur.has(l)).length;
  return { added, removed, unchanged };
}

/** Server-side brief state for persistent projects (optional: the legacy flow stays local-only). */
export interface BriefServerProps {
  projectId: string;
  versions: BriefVersionInfo[];
  current: BriefVersionInfo | null;
  pending: BriefVersionInfo | null;
  /** Real persisted readiness from project state (Issue 6). Never claims client approval. */
  readiness?: BriefReadiness | null;
  clarification?: ClarificationProgress | null;
  revalidating?: boolean;
  onChanged: () => void | Promise<void>;
}

interface Props {
  result: AnalysisResponseV3;
  onBackToAnalysis: () => void;
  onNewRequest: () => void;
  server?: BriefServerProps;
}

type Mode = "split" | "edit" | "preview";

const SOURCE_LABEL: Record<string, string> = {
  generated: "Generated",
  manual_edit: "Manual edit",
  regenerated: "Regenerated from clarification",
};

export function BriefEditor({ result, onBackToAnalysis, onNewRequest, server }: Props) {
  const initialTitle = server?.current?.title || result.brief.title || result.project.title;
  const initialMarkdown = server?.current?.markdown || result.brief.markdown;
  const draft = useBriefDraft({
    requestId: server ? `project:${server.projectId}:${server.current?.id ?? "none"}` : requestFingerprint(result.original_request || result.request_id),
    initialTitle,
    initialMarkdown,
  });
  const { copied, failed, copy } = useCopy();
  const [mode, setMode] = useState<Mode>("split");
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [applying, setApplying] = useState(false);
  const [previewVersion, setPreviewVersion] = useState<BriefVersionInfo | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [pendingDiff, setPendingDiff] = useState<{ added: string[]; removed: string[]; unchanged: number } | null>(null);

  // Summarise what the regenerated brief changes while a manual edit is being protected.
  const pendingBrief = server?.pending ?? null;
  const currentMarkdown = server?.current?.markdown ?? "";
  const serverProjectId = server?.projectId ?? "";
  useEffect(() => {
    if (!pendingBrief) {
      setPendingDiff(null);
      return;
    }
    if (pendingBrief.markdown) {
      setPendingDiff(summariseBriefDiff(currentMarkdown, pendingBrief.markdown));
      return;
    }
    let alive = true;
    getBriefVersion(serverProjectId, pendingBrief.id)
      .then((full) => {
        if (alive) setPendingDiff(summariseBriefDiff(currentMarkdown, full.markdown || ""));
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [pendingBrief, currentMarkdown, serverProjectId]);

  // When the server's current version changes (e.g. after regeneration or applying), reload the
  // editor only if the user has no unsaved local edits.
  useEffect(() => {
    if (!server?.current) return;
    if (!draft.isEdited) {
      draft.setTitle(server.current.title);
      draft.setMarkdown(server.current.markdown || "");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [server?.current?.id]);

  const saveToProject = async () => {
    if (!server?.current) return;
    setSaving(true);
    setSaveError(null);
    setConflict(null);
    try {
      await saveBrief(server.projectId, {
        base_version_id: server.current.id,
        title: draft.title,
        markdown: draft.markdown,
      });
      setSavedNotice("Saved as a new version in this project.");
      await server.onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.code === "version_conflict") {
        setConflict(err.message);
      } else if (err instanceof ApiError) {
        setSaveError(err.message);
      } else {
        setSaveError("Could not save the brief. Check your connection and retry.");
      }
    } finally {
      setSaving(false);
    }
  };

  const applyRegenerated = async () => {
    if (!server?.pending) return;
    setApplying(true);
    setSaveError(null);
    try {
      await applyBriefVersion(server.projectId, server.pending.id);
      await server.onChanged();
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "Could not apply the regenerated brief.");
    } finally {
      setApplying(false);
    }
  };

  const openVersion = async (v: BriefVersionInfo) => {
    if (!server) return;
    if (v.markdown) {
      setPreviewVersion(v);
      return;
    }
    setPreviewLoading(true);
    try {
      const full = await getBriefVersion(server.projectId, v.id);
      setPreviewVersion(full);
    } finally {
      setPreviewLoading(false);
    }
  };

  const reloadFromServer = async () => {
    if (!server) return;
    await server.onChanged();
    draft.resetToOriginal();
    setConflict(null);
  };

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

  // Readiness (Issue 6): prefer the persisted project state; otherwise derive from this analysis.
  const blockingDecisions = pendingDecisions.filter((m) => m.priority === "blocker").length;
  const derivedUnresolvedQuestions = openQuestions.length;
  const derivedReady =
    pendingDecisions.length === 0 && result.contradictions.length === 0 && result.unclear_requirements.length === 0 && openQuestions.length === 0;
  const readiness: BriefReadiness =
    server?.readiness ??
    (derivedReady
      ? {
          ready: true,
          blocking_decisions: 0,
          unresolved_questions: 0,
          label: "Ready for Final Review",
          detail: "All required decisions are resolved. Review the brief and confirm the scope before sending.",
        }
      : {
          ready: false,
          blocking_decisions: blockingDecisions,
          unresolved_questions: derivedUnresolvedQuestions,
          label: "Draft Brief — Clarification Pending",
          detail: `${blockingDecisions} blocking decision${blockingDecisions === 1 ? "" : "s"} and ${derivedUnresolvedQuestions} unresolved question${derivedUnresolvedQuestions === 1 ? "" : "s"} remain. Review these before finalizing the project scope.`,
        });
  const revalidating = Boolean(server?.revalidating);

  const handleCopy = async () => {
    await copy(draft.getCopyableText());
  };

  const savedTime = draft.draftSavedAt
    ? new Date(draft.draftSavedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : null;

  return (
    <div className="mx-auto max-w-page px-4 pb-24 pt-6 sm:px-6 lg:px-10">
      {/* Toolbar */}
      <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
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
          <div className="flex items-center rounded-lg border border-line bg-paper-raised p-0.5 text-[12px]" role="group" aria-label="Editor layout">
            {(["split", "edit", "preview"] as Mode[]).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                aria-pressed={mode === m}
                className={`rounded-md px-2.5 py-1.5 font-medium capitalize transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-teal ${
                  mode === m ? "bg-ink text-paper shadow-inset" : "text-ink-muted hover:text-ink"
                }`}
              >
                {m === "split" ? "Split" : m === "edit" ? "Edit" : "Preview"}
              </button>
            ))}
          </div>
          {server && server.current ? (
            <button type="button" className="btn-ghost" onClick={() => void saveToProject()} disabled={saving || !draft.isEdited} data-testid="save-brief-version" title="Save your edits as a new version in this project">
              {saving ? <Spinner className="h-4 w-4" /> : <Save className="h-4 w-4" aria-hidden="true" />} {saving ? "Saving…" : "Save version"}
            </button>
          ) : (
            <button type="button" className="btn-ghost" onClick={draft.saveNow} title="Save a local draft in this browser">
              <Save className="h-4 w-4" aria-hidden="true" /> Save draft
            </button>
          )}
          <button type="button" className="btn-primary" onClick={handleCopy} data-testid="copy-brief">
            {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
            {copied ? "Copied brief" : "Copy brief"}
          </button>
        </div>
      </div>

      {/* Brief readiness indicator (Issue 6) — derived from persisted project state */}
      <div
        className={`mb-4 rounded-xl border px-4 py-3 ${
          readiness.ready ? "border-teal-line bg-teal-soft/60" : "border-amber-line bg-amber-soft/70"
        }`}
        data-testid="brief-readiness"
        data-ready={readiness.ready ? "true" : "false"}
        role="status"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex min-w-0 items-start gap-2.5">
            <span
              className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border bg-paper ${
                readiness.ready ? "border-teal-line text-teal-deep" : "border-amber-line text-amber"
              }`}
            >
              {readiness.ready ? <Check className="h-4 w-4" aria-hidden="true" /> : <AlertTriangle className="h-4 w-4" aria-hidden="true" />}
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`text-[13.5px] font-semibold ${readiness.ready ? "text-teal-deep" : "text-ink"}`} data-testid="brief-readiness-label">
                  {readiness.label}
                </span>
                {revalidating && <Pill tone="amber">Revalidation in progress</Pill>}
                {server?.clarification && !revalidating && (server.clarification.questions_total ?? 0) > 0 && (
                  <Pill tone={server.clarification.fully_resolved ? "teal" : "neutral"}>
                    Responses {server.clarification.responses_complete ? "complete" : `${server.clarification.responses_received}/${server.clarification.questions_total}`} · Resolved{" "}
                    {server.clarification.questions_resolved}/{server.clarification.questions_total}
                  </Pill>
                )}
              </div>
              {readiness.detail && (
                <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-soft" data-testid="brief-readiness-detail">
                  {readiness.detail}
                </p>
              )}
              {!readiness.ready && (
                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11.5px] text-ink-muted">
                  {readiness.blocking_decisions > 0 && (
                    <span data-testid="readiness-blockers">
                      {readiness.blocking_decisions} blocking decision{readiness.blocking_decisions === 1 ? "" : "s"}
                    </span>
                  )}
                  {readiness.unresolved_questions > 0 && (
                    <span data-testid="readiness-unresolved">
                      {readiness.unresolved_questions} unresolved question{readiness.unresolved_questions === 1 ? "" : "s"}
                    </span>
                  )}
                  <span>Unresolved items are not part of confirmed scope. You can still edit the brief now.</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Status strip */}
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-lg border border-line bg-paper-raised px-3.5 py-2 text-[12px] text-ink-muted">
        <span className="inline-flex items-center gap-1.5">
          <FilePenLine className="h-3.5 w-3.5" aria-hidden="true" />
          {draft.isEdited ? <span className="font-medium text-amber">Edited — copy and preview use your version</span> : "Original generated brief"}
        </span>
        {server?.current && (
          <span className="inline-flex items-center gap-1.5">
            <Pill tone={server.current.status === "current" ? "teal" : "amber"}>
              v{server.current.version_number} · {SOURCE_LABEL[server.current.source] ?? server.current.source}
            </Pill>
          </span>
        )}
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

      {server && (
        <div className="mb-4 space-y-2.5">
          {server.pending && (
            <div className="rounded-xl border border-amber-line bg-amber-soft/80 px-4 py-3.5" data-testid="pending-brief-banner" role="status">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-2.5">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber" aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[13.5px] font-semibold text-ink">
                      A regenerated brief (v{server.pending.version_number}) is ready from the latest client answers
                    </div>
                    <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-soft">
                      Your edited version was kept as current and was not overwritten. Review what changed, then apply the regenerated
                      version when you are happy.
                    </p>
                  </div>
                </div>
                <span className="flex flex-wrap gap-2">
                  <button type="button" className="btn-ghost btn-sm" onClick={() => void openVersion(server.pending!)}>
                    View regenerated
                  </button>
                  <button type="button" className="btn-primary btn-sm" onClick={() => void applyRegenerated()} disabled={applying} data-testid="apply-regenerated-brief">
                    {applying ? <Spinner className="h-3.5 w-3.5" /> : null}
                    {applying ? "Applying…" : "Apply regenerated brief"}
                  </button>
                </span>
              </div>
              {pendingDiff && (pendingDiff.added.length > 0 || pendingDiff.removed.length > 0) && (
                <details className="mt-2.5 rounded-lg border border-amber-line/70 bg-paper/70 px-3 py-2 text-[12px]" data-testid="pending-brief-diff">
                  <summary className="cursor-pointer font-medium text-ink">
                    What the regenerated version changes ({pendingDiff.added.length} added · {pendingDiff.removed.length} removed)
                  </summary>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {pendingDiff.added.length > 0 && (
                      <div>
                        <div className="eyebrow mb-1 !text-teal-deep">Added</div>
                        <ul className="space-y-0.5 text-ink-soft">
                          {pendingDiff.added.map((l, i) => (
                            <li key={i} className="truncate" title={l}>{l}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {pendingDiff.removed.length > 0 && (
                      <div>
                        <div className="eyebrow mb-1 !text-brick">Removed</div>
                        <ul className="space-y-0.5 text-ink-soft">
                          {pendingDiff.removed.map((l, i) => (
                            <li key={i} className="truncate line-through decoration-ink-faint" title={l}>{l}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </details>
              )}
            </div>
          )}
          {conflict && (
            <Notice
              tone="error"
              action={
                <button type="button" className="btn-ghost btn-xs" onClick={() => void reloadFromServer()}>
                  Load latest version
                </button>
              }
            >
              {conflict}
            </Notice>
          )}
          {saveError && <Notice tone="error">{saveError}</Notice>}
          {savedNotice && <Notice tone="success">{savedNotice}</Notice>}
        </div>
      )}

      {draft.restoredNotice && (
        <Notice
          tone="success"
          className="mb-4"
          action={
            <button type="button" className="btn-quiet text-teal-deep" onClick={draft.dismissRestoredNotice}>
              Dismiss
            </button>
          }
        >
          <span className="inline-flex items-center gap-1.5">
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Your saved draft from this browser was restored.
          </span>
        </Notice>
      )}

      {failed && (
        <Notice tone="error" className="mb-4">
          Your browser blocked clipboard access. Open the Edit or Preview tab, select the text and copy it manually.
        </Notice>
      )}

      {/* Editor + preview */}
      <div className={`grid gap-5 ${mode === "split" ? "lg:grid-cols-2" : "grid-cols-1"}`}>
        {mode !== "preview" && (
          <section className="paper-card overflow-hidden" aria-label="Brief editor">
            <div className="flex items-center justify-between border-b border-line bg-paper px-4 py-2.5">
              <span className="eyebrow inline-flex items-center gap-1.5"><FilePenLine className="h-3.5 w-3.5" aria-hidden="true" /> Markdown source</span>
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
            <div className="flex items-center justify-between border-b border-line bg-paper px-4 py-2.5">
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
          <SectionHeader
            id="sec-deliverables"
            title="Deliverables checklist"
            meta={
              <span>
                Confirmed scope only · {result.deliverables.filter((d) => isDeliverableChecked(d.title)).length}/{result.deliverables.length} ticked
              </span>
            }
          />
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
          <SectionHeader id="sec-pending" title="Pending decisions" />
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
          <SectionHeader id="sec-open-questions" title="Open questions" meta={openQuestions.length > 0 ? `${openQuestions.length} listed in the brief` : undefined} />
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

      {server && server.versions.length > 0 && (
        <section className="mt-8" aria-labelledby="sec-brief-versions" data-testid="brief-version-history">
          <SectionHeader
            id="sec-brief-versions"
            title="Brief version history"
            description="Every generated, edited and regenerated version is kept. Older versions are never overwritten."
          />
          <ul className="paper-card divide-y divide-line">
            {server.versions.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-[12.5px]">
                <span className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-mono text-[11.5px] font-medium text-ink-muted">v{v.version_number}</span>
                  <span className="truncate font-medium text-ink">{v.title || "Untitled"}</span>
                  <Pill tone="neutral">{SOURCE_LABEL[v.source] ?? v.source}</Pill>
                  {v.status === "current" && <Pill tone="teal">Current</Pill>}
                  {v.status === "pending_review" && <Pill tone="amber">Awaiting review</Pill>}
                  {v.status === "superseded" && <span className="text-[10.5px] text-ink-faint">Superseded</span>}
                  <span className="inline-flex items-center gap-1 text-[11px] text-ink-muted">
                    <Clock className="h-3 w-3" aria-hidden="true" /> {new Date(v.created_at).toLocaleString()}
                  </span>
                </span>
                <button type="button" className="btn-quiet text-teal" onClick={() => void openVersion(v)}>
                  <Eye className="h-3.5 w-3.5" aria-hidden="true" /> View
                </button>
              </li>
            ))}
          </ul>
          {previewLoading && <p className="mt-2 text-[12px] text-ink-muted">Loading version…</p>}
          {previewVersion && (
            <div className="paper-card mt-3 overflow-hidden" data-testid="brief-version-preview">
              <div className="flex items-center justify-between border-b border-line px-4 py-2">
                <span className="eyebrow">Version {previewVersion.version_number} — {previewVersion.title}</span>
                <button type="button" className="btn-quiet" onClick={() => setPreviewVersion(null)}>Close</button>
              </div>
              <div className="thin-scroll max-h-96 overflow-y-auto px-6 py-4">
                <div className="brief-doc">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{previewVersion.markdown || ""}</ReactMarkdown>
                </div>
              </div>
            </div>
          )}
        </section>
      )}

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
