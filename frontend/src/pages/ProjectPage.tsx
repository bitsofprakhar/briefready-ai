import { AlertTriangle, ArrowRight, Check, Copy, FileText, KeyRound, MessageSquareText, Paperclip, RefreshCw, Trash2, Wifi, WifiOff } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import { AnalysisWorkspace } from "../components/AnalysisWorkspace";
import { AnalyzingPanel } from "../components/AnalyzingPanel";
import { SharePanel } from "../components/SharePanel";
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
      ? "border-teal/30 bg-teal-soft text-teal-deep"
      : connection === "offline"
        ? "border-brick-line bg-brick-soft text-brick"
        : "border-amber-line bg-amber-soft text-amber";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11.5px] font-medium ${tone}`} data-testid="connection-state" data-state={connection}>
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

export function ProjectPage({ projectId, view, navigate, onNewRequest }: Props) {
  const { state, loading, error, refresh, connection, stages } = useProject({ projectId });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [showKey, setShowKey] = useState(false);
  const [recoveryCode, setRecoveryCode] = useState<string>("");
  const [changes, setChanges] = useState<{ added: { title: string; classification: string }[]; removed: { title: string; classification: string }[]; changed: { title: string; from: string; to: string }[] } | null>(null);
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

  // Default selection: blocker + high questions not yet shared, when an analysis first appears.
  useEffect(() => {
    if (!state || selected.size > 0) return;
    const preselect = state.questions.filter((q) => (q.priority === "blocker" || q.priority === "high") && q.status === "pending").map((q) => q.id);
    if (preselect.length > 0) setSelected(new Set(preselect));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state?.analysis_version]);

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

  if (loading && !state) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 sm:px-6">
        <div className="paper-card px-6 py-10 text-center">
          <RefreshCw className="mx-auto mb-3 h-5 w-5 animate-spin text-teal" aria-hidden="true" />
          <p className="text-[14px] text-ink-soft">Loading your project…</p>
        </div>
      </div>
    );
  }

  if (error && !state) {
    const title = ERROR_TITLES[error.code] ?? "This project could not be opened";
    return (
      <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="paper-card overflow-hidden" role="alert">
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
            <div className="mt-4 flex flex-wrap gap-2">
              <input
                value={recoveryCode}
                onChange={(e) => setRecoveryCode(e.target.value)}
                placeholder="Paste recovery code"
                className="min-w-0 flex-1 rounded-lg border border-line bg-paper px-3 py-2 font-mono text-[12.5px] text-ink focus:border-teal focus:outline-none"
                data-testid="recovery-input"
              />
              <button type="button" className="btn-primary" onClick={() => navigate(`/recover?code=${encodeURIComponent(recoveryCode.trim())}`)}>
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
        </motion.div>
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
        <div className="paper-card overflow-hidden" role="alert">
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

  // ------------------------------------------------------------------ brief view
  if (view === "brief") {
    return (
      <BriefEditor
        result={analysis}
        onBackToAnalysis={() => navigate(`/projects/${projectId}`)}
        onNewRequest={onNewRequest}
        server={{
          projectId,
          versions: state.brief_versions,
          current: state.current_brief,
          pending: state.pending_brief,
          onChanged: async () => {
            await refresh();
          },
        }}
      />
    );
  }

  const sharePanel = (
    <SharePanel
      projectId={projectId}
      questions={state.questions}
      selectedIds={selectedIds}
      rounds={state.rounds}
      tokens={state.share_tokens}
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

  const statusTone = (status: string) => {
    if (status === "resolved") return "bg-teal-soft text-teal-deep";
    if (status === "needs_further_clarification") return "bg-brick-soft text-brick";
    if (status === "shared" || status === "answered" || status === "under_review") return "bg-slateblue-soft text-slateblue";
    if (status === "withdrawn") return "bg-paper-sunk text-ink-faint";
    return "bg-paper-sunk text-ink-muted";
  };
  const statusLabel: Record<string, string> = {
    pending: "Not shared",
    shared: "Awaiting client",
    answered: "Answered — revalidating",
    under_review: "Under review",
    resolved: "Resolved",
    needs_further_clarification: "Needs further clarification",
    withdrawn: "Withdrawn",
  };

  return (
    <div>
      {/* Project bar */}
      <div className="mx-auto max-w-page px-4 pt-4 sm:px-6 lg:px-10">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-paper-raised px-3.5 py-2.5 text-[12px]">
          <div className="flex flex-wrap items-center gap-2 text-ink-muted">
            <button type="button" className="btn-quiet" onClick={onNewRequest}>
              ← New request
            </button>
            <span aria-hidden="true">·</span>
            <span data-testid="project-id" className="font-mono text-[11px]">{projectId.slice(0, 8)}</span>
            <span aria-hidden="true">·</span>
            <span data-testid="analysis-version">Analysis v{state.analysis_version}</span>
            <span aria-hidden="true">·</span>
            <ConnectionBadge connection={connection} />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button type="button" className="btn-quiet" onClick={() => setShowKey((v) => !v)} data-testid="toggle-recovery-code">
              <KeyRound className="h-3.5 w-3.5" aria-hidden="true" /> Recovery code
            </button>
            <button type="button" className="btn-quiet" onClick={() => void run(() => startAnalysis(projectId))} disabled={busy} data-testid="reanalyse">
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Re-analyse
            </button>
            <button
              type="button"
              className="btn-quiet text-brick"
              onClick={() => {
                if (window.confirm("Delete this project and all its sources, answers and brief versions?")) {
                  void deleteProject(projectId).then(() => onNewRequest());
                }
              }}
              data-testid="delete-project"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> Delete project
            </button>
          </div>
        </div>

        {showKey && (
          <div className="mb-4 rounded-xl border border-line bg-paper-raised px-4 py-3 text-[12.5px] leading-relaxed text-ink-soft" data-testid="recovery-panel">
            <div className="eyebrow mb-1">Project recovery code</div>
            <p>
              This project is tied to this browser (no login). Save this code somewhere safe to open the project on another device, or
              paste it in the “Recover project” box on the home page. Anyone with this code can manage the project, so keep it private.
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <code className="min-w-0 flex-1 break-all rounded-lg border border-line bg-paper px-2.5 py-1.5 font-mono text-[11.5px] text-ink" data-testid="recovery-code">
                {localStorage.getItem("briefready.owner_key") ?? ""}
              </code>
              <button type="button" className="btn-ghost" onClick={() => void copy(localStorage.getItem("briefready.owner_key") ?? "")}>
                {copied ? <Check className="h-4 w-4 text-teal" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />} Copy
              </button>
              <button
                type="button"
                className="btn-ghost"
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

        {actionError && (
          <div role="alert" className="mb-4 rounded-lg border border-brick-line bg-brick-soft px-3.5 py-2 text-[12.5px] text-brick">
            {actionError}
          </div>
        )}

        {newNotice && state.analysis_version > 1 && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-teal/30 bg-teal-soft px-3.5 py-2 text-[12.5px] text-teal-deep" data-testid="live-update-notice" role="status">
            <span className="inline-flex items-center gap-1.5">
              <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" /> {newNotice}
            </span>
            <span className="flex items-center gap-1.5">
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
            </span>
          </div>
        )}

        {state.pending_brief && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-line bg-amber-soft px-3.5 py-2 text-[12.5px] text-ink" data-testid="pending-brief-notice">
            <span className="inline-flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5 text-amber" aria-hidden="true" /> A regenerated brief (v{state.pending_brief.version_number}) is ready. Your manual edits were kept.
            </span>
            <button type="button" className="btn-quiet text-teal-deep" onClick={() => navigate(`/projects/${projectId}/brief`)}>
              Review in brief editor
            </button>
          </div>
        )}

        {/* Clarification rounds status strip */}
        {state.rounds.length > 0 && (
          <div className="mb-4 flex flex-wrap gap-2" data-testid="round-status-strip">
            {state.rounds.map((round) => (
              <div key={round.id} className="flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-paper-raised px-2.5 py-1.5 text-[11.5px]">
                <span className="font-semibold text-ink">Round {round.round_number}</span>
                {round.questions.map((q) => (
                  <span
                    key={q.id}
                    className={`rounded px-1.5 py-0.5 font-medium ${statusTone(q.status)}`}
                    title={q.question}
                    data-testid={`round-status-${q.question_id}`}
                  >
                    {q.status === "resolved" ? "✓ " : q.status === "needs_further_clarification" ? "! " : ""}
                    {statusLabel[q.status] ?? q.status}
                  </span>
                ))}
              </div>
            ))}
          </div>
        )}

        {changes && (changes.added.length > 0 || changes.removed.length > 0 || changes.changed.length > 0) && (
          <details className="mb-4 rounded-xl border border-line bg-paper-raised px-3.5 py-2.5 text-[12.5px]" data-testid="version-changes">
            <summary className="cursor-pointer font-medium text-ink">
              What changed after revalidation (v{state.analysis_version - 1} → v{state.analysis_version})
            </summary>
            <div className="mt-2 space-y-1 text-ink-soft">
              {changes.changed.map((c, i) => (
                <p key={`c-${i}`}>Changed: <span className="font-medium">{c.title}</span> — {c.from} → {c.to}</p>
              ))}
              {changes.added.map((c, i) => (
                <p key={`a-${i}`}>Added: <span className="font-medium">{c.title}</span> ({c.classification})</p>
              ))}
              {changes.removed.map((c, i) => (
                <p key={`r-${i}`}>Removed: <span className="font-medium">{c.title}</span> ({c.classification})</p>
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
      />

      {/* Sources manager */}
      <section className="mx-auto max-w-page px-4 pb-16 sm:px-6 lg:px-10" aria-labelledby="sec-sources" data-testid="sources-manager">
        <div className="paper-card overflow-hidden">
          <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
            <div>
              <div className="eyebrow mb-1">Project sources</div>
              <h2 id="sec-sources" className="font-display text-[22px] leading-tight text-ink">Documents, screenshots and transcripts</h2>
              <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-ink-soft">
                Add another source or remove one, then re-analyse. Raw files are never stored — only the extracted text and its source references.
              </p>
            </div>
          </div>
          <ul className="divide-y divide-line" data-testid="sources-list">
            {sources.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-[13px] sm:px-6">
                <span className="flex h-7 w-7 items-center justify-center rounded-md border border-line bg-paper text-ink-muted">
                  {s.kind === "clarification_answer" ? <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" /> : s.kind === "text" ? <FileText className="h-3.5 w-3.5" aria-hidden="true" /> : <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium text-ink">{s.label}</span>
                  <span className="text-[11.5px] text-ink-muted">
                    {s.kind}
                    {typeof s.char_count === "number" ? ` · ${formatNumber(s.char_count)} characters` : ""}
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
          <div className="border-t border-line bg-paper px-5 py-4 sm:px-6">
            <div className="grid gap-3 lg:grid-cols-2">
              <div>
                <label htmlFor="add-source-text" className="eyebrow mb-1 block">Paste more client text (e.g. an email or meeting notes)</label>
                <textarea
                  id="add-source-text"
                  value={addText}
                  onChange={(e) => setAddText(e.target.value)}
                  rows={3}
                  placeholder="Paste additional client messages, notes or a transcript here…"
                  className="w-full resize-y rounded-lg border border-line bg-paper-raised px-3 py-2 text-[13px] leading-relaxed text-ink focus:border-teal focus:outline-none"
                  data-testid="add-source-text"
                />
              </div>
              <div className="flex flex-col justify-between gap-2">
                <label className="block">
                  <span className="eyebrow mb-1 block">Upload files (PDF, DOCX, PNG/JPG/WebP, TXT/MD)</span>
                  <input
                    type="file"
                    multiple
                    accept=".pdf,.docx,.png,.jpg,.jpeg,.webp,.txt,.md,.csv"
                    onChange={(e) => setAddFiles(Array.from(e.target.files || []))}
                    className="block w-full rounded-lg border border-line bg-paper-raised px-2.5 py-1.5 text-[12.5px] text-ink-soft file:mr-2 file:rounded-md file:border-0 file:bg-ink file:px-2.5 file:py-1 file:text-[12px] file:text-paper"
                    data-testid="add-source-files"
                  />
                </label>
                <button
                  type="button"
                  className="btn-primary self-start"
                  disabled={busy || adding || (!addText.trim() && addFiles.length === 0)}
                  data-testid="add-source-submit"
                  onClick={() => {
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
                  }}
                >
                  {adding ? "Adding…" : "Add source"}
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
