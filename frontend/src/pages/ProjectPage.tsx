import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  Clock,
  Copy,
  FileText,
  KeyRound,
  MessageSquareText,
  Paperclip,
  Plus,
  RefreshCw,
  Trash2,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { AnalysisWorkspace } from "../components/AnalysisWorkspace";
import { AnalyzingPanel } from "../components/AnalyzingPanel";
import { SharePanel } from "../components/SharePanel";
import { WorkflowBar } from "../components/WorkflowBar";
import type { WorkflowStepKey } from "../utils/workflow";
import { Notice, Pill, Spinner } from "../components/ui";
import { BriefEditor } from "../pages/BriefEditor";
import { ApiError } from "../types/analysis";
import type { ConnectionState } from "../hooks/useProject";
import { useProject } from "../hooks/useProject";
import { addSources, deleteProject, getChanges, removeSource, rotateOwnerKey, startAnalysis } from "../services/api";
import { useCopy } from "../hooks/useCopy";
import { formatNumber } from "../utils/format";

interface Props {
  projectId: string;
  view: "analysis" | "brief";
  navigate: (to: string) => void;
  onNewRequest: () => void;
}

const CONNECTION_LABEL: Record<ConnectionState, string> = {
  connecting: "Connecting…",
  live: "Live updates on",
  reconnecting: "Reconnecting…",
  polling: "Live updates paused — refreshing periodically",
  offline: "You are offline",
};

function ConnectionBadge({ connection }: { connection: ConnectionState }) {
  const tone =
    connection === "live"
      ? "border-teal-line bg-teal-soft text-teal-deep"
      : connection === "offline"
        ? "border-brick-line bg-brick-soft text-brick"
        : "border-amber-line bg-amber-soft text-amber";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11.5px] font-medium ${tone}`} data-testid="connection-state" data-state={connection} role="status">
      {connection === "live" ? <Wifi className="h-3.5 w-3.5" aria-hidden="true" /> : <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />}
      {CONNECTION_LABEL[connection]}
    </span>
  );
}

const ERROR_TITLES: Record<string, string> = {
  project_not_found: "Project not found on this browser",
  owner_key_required: "Project access key needed",
  invalid_owner_key: "Project access key invalid",
  network_error: "Connection problem",
};

const STATUS_TONE: Record<string, "teal" | "amber" | "brick" | "slate" | "neutral"> = {
  pending: "neutral",
  shared: "slate",
  answered: "amber",
  under_review: "amber",
  resolved: "teal",
  needs_further_clarification: "brick",
  withdrawn: "neutral",
  superseded: "neutral",
};
const STATUS_LABEL: Record<string, string> = {
  pending: "Not shared",
  shared: "Waiting for client",
  answered: "Answers received — revalidating",
  under_review: "Under review",
  resolved: "Resolved",
  needs_further_clarification: "Needs further clarification",
  withdrawn: "Withdrawn",
  superseded: "Superseded by a later round",
};

const SOURCE_KIND_LABEL: Record<string, string> = {
  text: "Client text",
  pdf: "PDF",
  docx: "Word document",
  image: "Screenshot",
  transcript: "Transcript",
  clarification_answer: "Client answer",
};

export function ProjectPage({ projectId, view, navigate, onNewRequest }: Props) {
  const { state, loading, error, refresh, connection, stages } = useProject({ projectId });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [showKey, setShowKey] = useState(false);
  const [recoveryCode, setRecoveryCode] = useState<string>("");
  const [changes, setChanges] = useState<{
    from_version: number | null;
    to_version: number | null;
    added: { title: string; classification: string }[];
    removed: { title: string; classification: string }[];
    changed: { title: string; from: string; to: string }[];
  } | null>(null);
  const { copied, copy } = useCopy();

  // Visible notice for live updates: driven by the analysis version advancing (a revalidation
  // completed after client answers) or by an analysis running after the first version.
  const prevVersionRef = useRef<number | null>(null);
  const [noticeVersion, setNoticeVersion] = useState<number | null>(null);
  useEffect(() => {
    if (!state) return;
    const v = state.analysis_version;
    if (prevVersionRef.current === null) {
      prevVersionRef.current = v;
      return;
    }
    if (v > prevVersionRef.current) {
      prevVersionRef.current = v;
      setNoticeVersion(v);
    }
  }, [state]);

  const revalidating = (state?.analysis_status === "running" || state?.analysis_status === "queued") && (state?.analysis_version ?? 0) > 1;
  const newNotice = revalidating
    ? "Client answers received — revalidating evidence and regenerating the brief…"
    : noticeVersion !== null && noticeVersion === state?.analysis_version && !state?.pending_brief
      ? "Client answers received — evidence revalidated and the brief regenerated."
      : null;

  // Fetch version changes when a new analysis version arrives.
  useEffect(() => {
    if (!state || state.analysis_version < 2) {
      setChanges(null);
      return;
    }
    let alive = true;
    getChanges(projectId)
      .then((c) => {
        if (alive) setChanges(c);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [projectId, state?.analysis_version, state]);

  // Default selection: blocker + high questions not yet shared. Re-evaluated when questions first
  // arrive (the analysis may still be running when the page opens), not only when the version changes.
  const questionCount = state?.questions.length ?? 0;
  useEffect(() => {
    if (!state || selected.size > 0) return;
    const preselect = state.questions.filter((q) => (q.priority === "blocker" || q.priority === "high") && q.status === "pending").map((q) => q.id);
    if (preselect.length > 0) setSelected(new Set(preselect));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state?.analysis_version, questionCount, state?.analysis_status]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setActionError(null);
    try {
      await fn();
      await refresh();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "The action could not be completed. Please retry.");
    } finally {
      setBusy(false);
    }
  };

  const analysis = state?.analysis ?? null;
  const sources = state?.sources ?? [];
  const [addText, setAddText] = useState("");
  const [addFiles, setAddFiles] = useState<File[]>([]);
  const [adding, setAdding] = useState(false);

  const selectedIds = useMemo(() => selected, [selected]);

  const scrollTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const goToStep = (step: WorkflowStepKey) => {
    if (step === "finalize") {
      navigate(`/projects/${projectId}/brief`);
      return;
    }
    if (step === "clarify" || step === "resolve") {
      scrollTo("decision-centre");
      return;
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  if (loading && !state) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 sm:px-6" data-testid="project-loading">
        <div className="paper-card overflow-hidden">
          <div className="flex items-center gap-2.5 border-b border-line px-6 py-4 text-[13px] text-ink-soft">
            <Spinner className="h-4 w-4 text-teal" /> Loading your project…
          </div>
          <div className="space-y-3 px-6 py-5" aria-hidden="true">
            <div className="h-3 w-1/3 animate-pulse rounded-md bg-paper-sunk" />
            <div className="h-3 w-2/3 animate-pulse rounded-md bg-paper-sunk" />
            <div className="h-3 w-1/2 animate-pulse rounded-md bg-paper-sunk" />
          </div>
        </div>
      </div>
    );
  }

  if (error && !state) {
    const title = ERROR_TITLES[error.code] ?? "This project could not be opened";
    return (
      <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
        <div className="paper-card overflow-hidden" role="alert" data-testid="project-error">
          <div className="flex items-start gap-3.5 border-b border-brick-line bg-brick-soft/60 px-6 py-5">
            <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-brick-line bg-paper-raised text-brick">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <div className="eyebrow !text-brick">Project access · {error.code.replace(/_/g, " ")}</div>
              <h1 className="mt-1 font-display text-[24px] leading-tight text-ink">{title}</h1>
            </div>
          </div>
          <div className="px-6 py-5">
            <p className="text-[14.5px] leading-relaxed text-ink">{error.message}</p>
            <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">
              Projects are tied to the browser that created them. To open this project on another device, enter its recovery code below.
            </p>
            <div className="mt-4 flex flex-col gap-2 sm:flex-row">
              <input
                value={recoveryCode}
                onChange={(e) => setRecoveryCode(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && recoveryCode.trim()) navigate(`/recover?code=${encodeURIComponent(recoveryCode.trim())}`);
                }}
                placeholder="Paste recovery code"
                aria-label="Recovery code"
                className="field min-w-0 flex-1 font-mono text-[12.5px]"
                data-testid="recovery-input"
              />
              <button type="button" className="btn-primary shrink-0" onClick={() => navigate(`/recover?code=${encodeURIComponent(recoveryCode.trim())}`)}>
                Recover project
              </button>
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-paper px-6 py-4">
            <button type="button" className="btn-ghost" onClick={onNewRequest}>
              Start a new analysis
            </button>
            <button type="button" className="btn-ghost" onClick={() => void refresh()} data-testid="retry-button">
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> Retry
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!state) return null;

  // ------------------------------------------------------------------ in-progress analysis
  if (state.analysis_status === "queued" || state.analysis_status === "running") {
    return (
      <AnalyzingPanel
        completed={stages}
        title={state.analysis_version > 1 ? "Revalidating with the client's answers" : "Reading the request the way a careful lead would"}
        subtitle={
          state.analysis_version > 1
            ? "Client answers are treated as new evidence. The same verification steps run again and a new brief version is generated."
            : undefined
        }
        footer={
          <div className="flex flex-wrap items-center justify-between gap-3">
            <ConnectionBadge connection={connection} />
            <p className="text-[12px] text-ink-muted">This page updates automatically — you can also refresh safely; the analysis is saved on the server.</p>
          </div>
        }
      />
    );
  }

  // ------------------------------------------------------------------ failed analysis
  if ((state.analysis_status === "failed" || state.analysis_status === "interrupted") && !analysis) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
        <div className="paper-card overflow-hidden" role="alert" data-testid="analysis-failed">
          <div className="flex items-start gap-3.5 border-b border-brick-line bg-brick-soft/60 px-6 py-5">
            <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-brick-line bg-paper-raised text-brick">
              <AlertTriangle className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <div className="eyebrow !text-brick">Analysis stopped · {(state.analysis_error?.code ?? "failed").replace(/_/g, " ")}</div>
              <h1 className="mt-1 font-display text-[24px] leading-tight text-ink">The analysis could not be completed</h1>
            </div>
          </div>
          <div className="px-6 py-5">
            <p className="text-[14.5px] leading-relaxed text-ink">{state.analysis_error?.message ?? "The analysis failed unexpectedly."}</p>
            <p className="mt-2 text-[13px] text-ink-muted">Your sources are saved. Retrying re-runs the analysis from them — nothing needs to be re-uploaded.</p>
            {actionError && <p className="mt-2 text-[13px] text-brick">{actionError}</p>}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-paper px-6 py-4">
            <button type="button" className="btn-ghost" onClick={() => navigate(`/projects/${projectId}`)}>
              View sources
            </button>
            <button type="button" className="btn-primary" onClick={() => void run(() => startAnalysis(projectId))} disabled={busy} data-testid="retry-analysis">
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> {busy ? "Starting…" : "Retry analysis"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!analysis) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6">
        <div className="paper-card px-6 py-8 text-center">
          <p className="text-[14px] text-ink-soft">No analysis yet for this project.</p>
          <button type="button" className="btn-primary mt-4" onClick={() => void run(() => startAnalysis(projectId))} disabled={busy}>
            Analyse sources
          </button>
        </div>
      </div>
    );
  }

  const statusStrip = state.rounds.length > 0 && (
    <div className="mb-4 flex flex-wrap gap-2" data-testid="round-status-strip">
      {state.rounds.map((round) => (
        <div key={round.id} className="flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-paper-raised px-2.5 py-1.5 text-[11.5px]">
          <span className="font-semibold text-ink">Round {round.round_number}</span>
          {round.questions.map((q) => (
            <span key={q.id} title={q.question} data-testid={`round-status-${q.question_id}`}>
              <Pill tone={STATUS_TONE[q.status] ?? "neutral"}>
                {q.status === "resolved" ? "✓ " : q.status === "needs_further_clarification" ? "! " : ""}
                {STATUS_LABEL[q.status] ?? q.status}
              </Pill>
            </span>
          ))}
        </div>
      ))}
    </div>
  );

  // ------------------------------------------------------------------ brief view
  if (view === "brief") {
    return (
      <div className="mx-auto max-w-page px-4 pt-4 sm:px-6 lg:px-10">
        <WorkflowBar state={state} view="brief" onGo={goToStep} />
        {newNotice && state.analysis_version > 1 && (
          <Notice
            tone="success"
            className="mb-4"
            data-testid="live-update-notice"
            action={
              !revalidating ? (
                <button type="button" className="btn-quiet text-teal-deep" onClick={() => setNoticeVersion(null)} aria-label="Dismiss notice">
                  Dismiss
                </button>
              ) : undefined
            }
          >
            {newNotice}
          </Notice>
        )}
        <BriefEditor
          result={analysis}
          onBackToAnalysis={() => navigate(`/projects/${projectId}`)}
          onNewRequest={onNewRequest}
          server={{
            projectId,
            versions: state.brief_versions,
            current: state.current_brief,
            pending: state.pending_brief,
            readiness: state.brief_readiness ?? null,
            clarification: state.clarification ?? null,
            revalidating,
            onChanged: async () => {
              await refresh();
            },
          }}
        />
      </div>
    );
  }

  const sharePanel = (
    <SharePanel
      projectId={projectId}
      projectTitle={analysis.project.title || state.project.title}
      questions={state.questions}
      selectedIds={selectedIds}
      rounds={state.rounds}
      tokens={state.share_tokens}
      revalidating={revalidating}
      analysisVersion={state.analysis_version}
      pendingBriefVersion={state.pending_brief?.version_number ?? null}
      onChanged={async () => {
        await refresh();
      }}
      onClearSelection={() => setSelected(new Set())}
    />
  );

  const handleToggleQuestion = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const addSource = () => {
    setAdding(true);
    setActionError(null);
    void addSources(projectId, { text: addText.trim() || undefined, files: addFiles.length ? addFiles : undefined })
      .then(async () => {
        setAddText("");
        setAddFiles([]);
        await refresh();
      })
      .catch((err) => setActionError(err instanceof ApiError ? err.message : "The source could not be added."))
      .finally(() => setAdding(false));
  };

  // Existing project sources + "Add more evidence" form, rendered in the context sidebar.
  const sourcesPanel = (
    <section className="paper-card overflow-hidden" aria-labelledby="sec-sources" data-testid="sources-manager">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <div className="eyebrow mb-0.5">Project sources</div>
          <h2 id="sec-sources" className="font-display text-[18px] leading-tight text-ink">
            Documents &amp; transcripts
          </h2>
          <p className="mt-1 text-[12px] leading-relaxed text-ink-muted">
            Sources behind the analysis. Raw files are never stored — only extracted text and references.
          </p>
        </div>
        <span className="rounded-md border border-line bg-paper px-2 py-0.5 text-[11px] font-medium text-ink-muted">
          {sources.length} source{sources.length === 1 ? "" : "s"}
        </span>
      </div>

      <ul className="divide-y divide-line" data-testid="sources-list">
        {sources.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-2.5 px-4 py-2.5 text-[12.5px]">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-paper text-ink-muted">
              {s.kind === "clarification_answer" ? (
                <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />
              ) : s.kind === "text" ? (
                <FileText className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-1.5">
                <span className="truncate font-medium text-ink">{s.label}</span>
                <Pill tone={s.kind === "clarification_answer" ? "teal" : "neutral"}>{SOURCE_KIND_LABEL[s.kind] ?? s.kind}</Pill>
              </span>
              <span className="mt-0.5 block text-[11.5px] text-ink-muted">
                {typeof s.char_count === "number" ? `${formatNumber(s.char_count)} characters` : ""}
                {s.meta && typeof s.meta.page_count === "number" ? ` · ${String(s.meta.page_count)} page(s)` : ""}
                {s.meta && s.meta.ocr_used ? " · text extracted with OCR" : ""}
              </span>
            </span>
            {s.kind !== "clarification_answer" && (
              <button
                type="button"
                className="btn-quiet text-brick"
                disabled={busy}
                onClick={() => void run(() => removeSource(projectId, s.id))}
                aria-label={`Remove ${s.label}`}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>

      <details className="group border-t border-line bg-paper" data-testid="add-evidence">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-2.5 text-[13px] font-medium text-ink transition hover:bg-paper-sunk/40">
          <span className="flex items-center gap-1.5">
            <Plus className="h-3.5 w-3.5 text-teal-deep" aria-hidden="true" /> Add more evidence
          </span>
          <ChevronDown className="h-3.5 w-3.5 text-ink-muted transition-transform group-open:rotate-180" aria-hidden="true" />
        </summary>
        <div className="space-y-3 border-t border-line px-4 py-3">
          <div>
            <label htmlFor="add-source-text" className="field-label">
              Paste more client text (email, notes or transcript)
            </label>
            <textarea
              id="add-source-text"
              value={addText}
              onChange={(e) => setAddText(e.target.value)}
              rows={3}
              placeholder="Paste additional client messages, notes or a transcript here…"
              className="field resize-y text-[12.5px] leading-relaxed"
              data-testid="add-source-text"
            />
          </div>
          <div>
            <label htmlFor="add-source-files" className="field-label">
              Upload files (PDF, DOCX, PNG/JPG/WebP, TXT/MD)
            </label>
            <input
              id="add-source-files"
              type="file"
              multiple
              accept=".pdf,.docx,.png,.jpg,.jpeg,.webp,.txt,.md,.csv"
              onChange={(e) => setAddFiles(Array.from(e.target.files || []))}
              className="block w-full rounded-lg border border-line bg-paper-raised px-2.5 py-1.5 text-[12px] text-ink-soft file:mr-2 file:rounded-md file:border-0 file:bg-ink file:px-2.5 file:py-1 file:text-[11.5px] file:text-paper"
              data-testid="add-source-files"
            />
          </div>
          {actionError && (
            <Notice tone="error" className="!px-2.5 !py-2 !text-[12px]">
              {actionError}
            </Notice>
          )}
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11.5px] leading-snug text-ink-muted">Then re-analyse to update the evidence.</span>
            <button
              type="button"
              className="btn-primary btn-sm shrink-0"
              disabled={busy || adding || (!addText.trim() && addFiles.length === 0)}
              data-testid="add-source-submit"
              onClick={addSource}
            >
              {adding ? "Adding…" : "Add source"}
            </button>
          </div>
        </div>
      </details>
    </section>
  );

  // ------------------------------------------------------------------ next best action (derived from state)
  const openQs = state.questions.filter((q) => q.status === "pending");
  const waitingQs = state.questions.filter((q) => q.status === "shared" || q.status === "answered" || q.status === "under_review");
  const followUpQs = state.questions.filter((q) => q.status === "needs_further_clarification");
  let nextAction: { text: string; label: string; onClick: () => void } | null = null;
  if (state.pending_brief) {
    nextAction = {
      text: `A regenerated brief (v${state.pending_brief.version_number}) from the client's answers is ready. Your manual edits were kept.`,
      label: "Review in brief editor",
      onClick: () => navigate(`/projects/${projectId}/brief`),
    };
  } else if (waitingQs.length > 0) {
    nextAction = {
      text: `${waitingQs.length} question${waitingQs.length === 1 ? " is" : "s are"} with the client. Answers arrive here automatically — no refresh needed.`,
      label: "View round status",
      onClick: () => scrollTo("decision-centre"),
    };
  } else if (followUpQs.length > 0) {
    nextAction = {
      text: `${followUpQs.length} answer${followUpQs.length === 1 ? "" : "s"} need a follow-up. Select them below and start the next round.`,
      label: "Go to Decision centre",
      onClick: () => scrollTo("decision-centre"),
    };
  } else if (openQs.length > 0) {
    nextAction = {
      text: `${openQs.length} question${openQs.length === 1 ? "" : "s"} ready to send. Review the selection, then generate a secure client clarification link.`,
      label: "Review & share",
      onClick: () => scrollTo("decision-centre"),
    };
  } else if (state.questions.length === 0) {
    nextAction = {
      text: "No clarification questions were generated — the request was specific enough. Review the brief and send it.",
      label: "Open brief editor",
      onClick: () => navigate(`/projects/${projectId}/brief`),
    };
  } else if (state.brief_readiness?.ready) {
    nextAction = {
      text: "All required decisions are resolved and no contradictions remain. Review the final brief and send it to your client.",
      label: "Open brief editor",
      onClick: () => navigate(`/projects/${projectId}/brief`),
    };
  } else {
    nextAction = {
      text: state.brief_readiness?.detail || "Some decisions still need clarification. Review the brief and unresolved items before sending.",
      label: "Open brief editor",
      onClick: () => navigate(`/projects/${projectId}/brief`),
    };
  }

  return (
    <div>
      {/* Project bar */}
      <div className="mx-auto max-w-page px-4 pt-4 sm:px-6 lg:px-10">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-xl border border-line bg-paper-raised px-3.5 py-2 text-[12px]">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-ink-muted">
            <button type="button" className="btn-quiet" onClick={onNewRequest}>
              ← All projects
            </button>
            <span aria-hidden="true" className="text-line-strong">|</span>
            <span data-testid="project-id" className="font-mono text-[11px]">{projectId.slice(0, 8)}</span>
            <span aria-hidden="true">·</span>
            <span data-testid="analysis-version">Analysis v{state.analysis_version}</span>
            <span aria-hidden="true">·</span>
            <ConnectionBadge connection={connection} />
          </div>
          <div className="flex flex-wrap items-center gap-1">
            <button type="button" className="btn-quiet" onClick={() => setShowKey((v) => !v)} data-testid="toggle-recovery-code" aria-expanded={showKey}>
              <KeyRound className="h-3.5 w-3.5" aria-hidden="true" /> Recovery code
            </button>
            <button type="button" className="btn-quiet" onClick={() => void run(() => startAnalysis(projectId))} disabled={busy} data-testid="reanalyse">
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden="true" /> Re-analyse
            </button>
            <button
              type="button"
              className="btn-quiet text-brick hover:bg-brick-soft hover:text-brick"
              onClick={() => {
                if (window.confirm("Delete this project and all its sources, answers and brief versions?")) {
                  void deleteProject(projectId).then(() => onNewRequest());
                }
              }}
              data-testid="delete-project"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> Delete
            </button>
          </div>
        </div>

        {showKey && (
          <div className="mb-4 rounded-xl border border-line bg-paper-raised px-4 py-3 text-[12.5px] leading-relaxed text-ink-soft" data-testid="recovery-panel">
            <div className="eyebrow mb-1">Project recovery code</div>
            <p>
              This project is tied to this browser (no login). Save this code to open the project on another device, or paste it in the
              “Recover a project” box on the home page. Anyone with this code can manage the project, so keep it private.
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <code className="token min-w-0 flex-1 break-all text-[11.5px]" data-testid="recovery-code">
                {localStorage.getItem("briefready.owner_key") ?? ""}
              </code>
              <button type="button" className="btn-ghost btn-sm" onClick={() => void copy(localStorage.getItem("briefready.owner_key") ?? "")}>
                {copied ? <Check className="h-4 w-4 text-teal" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />} Copy
              </button>
              <button
                type="button"
                className="btn-ghost btn-sm"
                onClick={() => {
                  if (window.confirm("Replace the recovery code? The old code will stop working immediately.")) {
                    void rotateOwnerKey(projectId).then((res) => {
                      try {
                        localStorage.setItem("briefready.owner_key", res.owner_key);
                      } catch {
                        // ignore
                      }
                      setShowKey(false);
                      void refresh();
                    });
                  }
                }}
                data-testid="rotate-recovery-code"
              >
                Replace code
              </button>
            </div>
          </div>
        )}

        <WorkflowBar state={state} view="analysis" onGo={goToStep} />

        <div className="space-y-2.5">
          {actionError && (
            <Notice tone="error">
              {actionError}
            </Notice>
          )}

          {newNotice && state.analysis_version > 1 && (
            <Notice
              tone="success"
              data-testid="live-update-notice"
              action={
                <>
                  {!revalidating && (
                    <button type="button" className="btn-quiet text-teal-deep" onClick={() => navigate(`/projects/${projectId}/brief`)}>
                      View brief <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  )}
                  {!revalidating && (
                    <button type="button" className="btn-quiet text-teal-deep" onClick={() => setNoticeVersion(null)} aria-label="Dismiss notice">
                      Dismiss
                    </button>
                  )}
                </>
              }
            >
              <span className="inline-flex items-center gap-1.5">
                <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" /> {newNotice}
              </span>
            </Notice>
          )}

          {state.pending_brief && (
            <Notice
              tone="warning"
              data-testid="pending-brief-notice"
              action={
                <button type="button" className="btn-ghost btn-xs" onClick={() => navigate(`/projects/${projectId}/brief`)}>
                  Review in brief editor
                </button>
              }
            >
              A regenerated brief (v{state.pending_brief.version_number}) is ready. Your manual edits were kept.
            </Notice>
          )}

          {nextAction && !newNotice && !state.pending_brief && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-paper-raised px-4 py-2.5 text-[12.5px] text-ink-soft" data-testid="next-action">
              <span className="flex min-w-0 items-start gap-2">
                <ArrowRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal" aria-hidden="true" />
                <span>{nextAction.text}</span>
              </span>
              <button type="button" className="btn-ghost btn-sm shrink-0" onClick={nextAction.onClick}>
                {nextAction.label}
              </button>
            </div>
          )}
        </div>

        {statusStrip}

        {changes && (changes.added.length > 0 || changes.removed.length > 0 || changes.changed.length > 0) && (
          <details className="mb-4 rounded-xl border border-line bg-paper-raised px-3.5 py-2.5 text-[12.5px]" data-testid="version-changes">
            <summary className="flex cursor-pointer list-none items-center gap-2 font-medium text-ink">
              <Clock className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
              What changed after revalidation (v{(state.analysis_version || 1) - 1} → v{state.analysis_version})
              <span className="ml-auto text-[11px] font-normal text-ink-muted">show</span>
            </summary>
            <div className="mt-2 space-y-1.5 border-t border-line pt-2 text-ink-soft">
              {changes.changed.map((c, i) => (
                <p key={`c-${i}`} className="flex flex-wrap items-center gap-1.5">
                  <Pill tone="teal">Changed</Pill> <span className="font-medium text-ink">{c.title}</span>
                  <span className="text-ink-muted">{c.from} → {c.to}</span>
                </p>
              ))}
              {changes.added.map((c, i) => (
                <p key={`a-${i}`} className="flex flex-wrap items-center gap-1.5">
                  <Pill tone="slate">Added</Pill> <span className="font-medium text-ink">{c.title}</span>
                  <span className="text-ink-muted">({c.classification})</span>
                </p>
              ))}
              {changes.removed.map((c, i) => (
                <p key={`r-${i}`} className="flex flex-wrap items-center gap-1.5">
                  <Pill tone="neutral">Removed</Pill> <span className="font-medium text-ink">{c.title}</span>
                  <span className="text-ink-muted">({c.classification})</span>
                </p>
              ))}
            </div>
          </details>
        )}
      </div>

      <AnalysisWorkspace
        result={analysis}
        onOpenBrief={() => navigate(`/projects/${projectId}/brief`)}
        onNewRequest={onNewRequest}
        projectQuestions={state.questions}
        selectedQuestionIds={selectedIds}
        onToggleQuestion={handleToggleQuestion}
        sharePanel={sharePanel}
        sourcesPanel={sourcesPanel}
      />
    </div>
  );
}

