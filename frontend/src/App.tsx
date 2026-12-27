import { ArrowRight, Check, Clock, FolderOpen, KeyRound, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { AppHeader } from "./components/AppHeader";
import { EmptyState, Notice, Pill, SectionHeader, Skeleton, Spinner } from "./components/ui";
import { AnalysisWorkspace } from "./components/AnalysisWorkspace";
import { BriefEditor } from "./pages/BriefEditor";
import { ClientClarificationPage } from "./pages/ClientClarificationPage";
import { ErrorState, AnalyzingState } from "./pages/AnalyzingState";
import { ProjectPage } from "./pages/ProjectPage";
import { RequestWorkspace, type UploadFileItem } from "./pages/RequestWorkspace";
import { useAnalysis } from "./hooks/useAnalysis";
import { useHealth } from "./hooks/useHealth";
import { useRoute } from "./hooks/useRoute";
import { ApiError, type AnalysisResponse, type ProjectSummary } from "./types/analysis";
import { createProject, listProjects, recoverProjects, setOwnerKey } from "./services/api";

type Screen = "input" | "analyzing" | "analysis" | "brief";

/** Home: request workspace for the persistent project flow, project list and recovery. */
function HomePage({
  navigate,
  onStartAnalysis,
}: {
  navigate: (to: string) => void;
  onStartAnalysis: (text: string, uploads?: UploadFileItem[]) => void;
}) {
  const { health, checked } = useHealth();
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [recoverCode, setRecoverCode] = useState("");
  const [recoverError, setRecoverError] = useState<string | null>(null);
  const [recovering, setRecovering] = useState(false);

  useEffect(() => {
    // A fresh visitor has no owner key yet: skip the request instead of getting a 401.
    let hasKey = false;
    try {
      hasKey = Boolean(localStorage.getItem("briefready.owner_key"));
    } catch {
      hasKey = false;
    }
    if (!hasKey) return;
    listProjects()
      .then((res) => setProjects(res.projects))
      .catch(() => undefined);
  }, []);

  const recover = async () => {
    const code = recoverCode.trim();
    if (!code) {
      setRecoverError("Paste the project recovery code first.");
      return;
    }
    setRecovering(true);
    setRecoverError(null);
    try {
      const res = await recoverProjects(code);
      setOwnerKey(code);
      if (res.projects.length === 1) {
        navigate(`/projects/${res.projects[0].id}`);
      } else {
        setProjects(res.projects);
        setRecoverCode("");
      }
    } catch (err) {
      setRecoverError(err instanceof ApiError ? (err as ApiError).message : "That recovery code could not be verified.");
    } finally {
      setRecovering(false);
    }
  };

  const statusTone = (status: string) => (status === "completed" ? "teal" : status === "failed" || status === "interrupted" ? "brick" : status === "running" || status === "queued" ? "amber" : "neutral");
  const statusLabel: Record<string, string> = { completed: "Analysed", failed: "Failed", interrupted: "Interrupted", running: "Analysing", queued: "Queued", none: "Empty" };

  return (
    <div className="mx-auto max-w-page px-4 pb-16 pt-2 sm:px-6 lg:px-10">
      <RequestWorkspace
        initialText=""
        maxChars={health?.max_input_chars ?? 12000}
        health={health}
        healthChecked={checked}
        errorMessage={null}
        onSubmit={onStartAnalysis}
        allowUploads
      />

      <div className="mt-12 grid gap-8 border-t border-line pt-8 lg:grid-cols-12 lg:gap-10">
        <section aria-labelledby="sec-projects" data-testid="projects-list" className="lg:col-span-7">
          <SectionHeader
            id="sec-projects"
            eyebrow="Continue where you left off"
            title="Your projects on this browser"
            meta={
              projects.length > 0 ? (
                <span>
                  {projects.length} saved
                </span>
              ) : undefined
            }
          />
          {projects.length === 0 ? (
            <EmptyState icon={<FolderOpen className="h-4 w-4 text-ink-muted" aria-hidden="true" />} title="No projects yet">
              Projects you analyse are saved here automatically — no account needed. Refresh or reopen this page to continue.
            </EmptyState>
          ) : (
            <ul className="paper-card divide-y divide-line overflow-hidden">
              {projects.map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => navigate(`/projects/${p.id}`)}
                    className="group flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition hover:bg-paper focus-visible:bg-paper focus-visible:outline-none"
                    data-testid={`project-${p.id}`}
                  >
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-[14px] font-medium text-ink">{p.title}</span>
                        <Pill tone={statusTone(p.status) as "teal" | "amber" | "brick" | "neutral"}>{statusLabel[p.status] ?? p.status}</Pill>
                      </span>
                      <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11.5px] text-ink-muted">
                        <span>{p.confirmed_count} confirmed</span>
                        <span>{p.question_count} question{p.question_count === 1 ? "" : "s"}</span>
                        <span>{p.source_count} source{p.source_count === 1 ? "" : "s"}</span>
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" aria-hidden="true" /> {new Date(p.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}
                        </span>
                      </span>
                    </span>
                    <ArrowRight className="h-4 w-4 shrink-0 text-ink-faint transition group-hover:translate-x-0.5 group-hover:text-teal" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="sec-recover" data-testid="recover-section" className="lg:col-span-5">
          <SectionHeader id="sec-recover" eyebrow="On another device" title="Recover a project" />
          <div className="paper-card px-4 py-4">
            <p className="text-[13px] leading-relaxed text-ink-soft">
              Projects are tied to the browser that created them. Paste a project’s recovery code (found under “Recovery code” in the
              project) to open it here.
            </p>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <input
                value={recoverCode}
                onChange={(e) => setRecoverCode(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void recover();
                }}
                placeholder="Paste recovery code"
                aria-label="Recovery code"
                className="field min-w-0 flex-1 font-mono text-[12.5px]"
                data-testid="home-recovery-input"
              />
              <button type="button" className="btn-ghost shrink-0" onClick={() => void recover()} disabled={recovering} data-testid="home-recover-button">
                {recovering ? <Spinner className="h-3.5 w-3.5" /> : <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />}
                {recovering ? "Checking…" : "Open project"}
              </button>
            </div>
            {recoverError && (
              <Notice tone="error" className="mt-2">
                {recoverError}
              </Notice>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

/** Legacy stateless flow (POST /api/analyze) — kept for compatibility and direct use. */
function LegacyFlow({ navigate }: { navigate: (to: string) => void }) {
  const { state, analyze, cancel, reset } = useAnalysis();
  const { health, checked } = useHealth();
  const [screen, setScreen] = useState<Screen>("input");
  const [lastText, setLastText] = useState("");

  useEffect(() => {
    if (state.status === "analyzing") setScreen("analyzing");
    else if (state.status === "success" && state.result) setScreen((s) => (s === "brief" ? "brief" : "analysis"));
    else if (state.status === "error") setScreen("analyzing");
  }, [state.status, state.result]);

  const maxChars = health?.max_input_chars ?? 12000;

  const startAnalysis = (text: string) => {
    setLastText(text);
    setScreen("analyzing");
    void analyze(text);
  };

  const newRequest = () => {
    reset();
    setScreen("input");
  };

  return (
    <div>
      <AppHeader
        onHome={newRequest}
        onNewAnalysis={screen !== "input" && screen !== "analyzing" ? newRequest : undefined}
        showNew={screen === "analysis" || screen === "brief"}
      />
      <main>
        {screen === "input" && (
          <RequestWorkspace initialText={lastText} maxChars={maxChars} health={health} healthChecked={checked} errorMessage={null} onSubmit={startAnalysis} />
        )}
        {screen === "analyzing" && (
          <>
            {state.status === "error" && state.error ? (
              <ErrorState
                error={state.error}
                text={state.submittedText || lastText}
                onRetry={() => startAnalysis(state.submittedText || lastText)}
                onEdit={() => {
                  setLastText(state.submittedText || lastText);
                  reset();
                  setScreen("input");
                }}
              />
            ) : (
              <AnalyzingState completed={state.completedStages} activeStage={state.activeStage} onCancel={cancel} text={state.submittedText} />
            )}
          </>
        )}
        {screen === "analysis" && state.result && (
          <LegacyWorkspace
            result={state.result}
            onOpenBrief={() => setScreen("brief")}
            onNewRequest={newRequest}
            onOpenPersistent={(id) => navigate(`/projects/${id}`)}
          />
        )}
        {screen === "brief" && state.result && (
          <LegacyBrief result={state.result} onBackToAnalysis={() => setScreen("analysis")} onNewRequest={newRequest} />
        )}
      </main>
    </div>
  );
}

function LegacyWorkspace({
  result,
  onOpenBrief,
  onNewRequest,
  onOpenPersistent,
}: {
  result: AnalysisResponse;
  onOpenBrief: () => void;
  onNewRequest: () => void;
  onOpenPersistent: (id: string) => void;
}) {
  const [saving, setSaving] = useState(false);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const save = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const state = await createProject({ text: result.original_request });
      setSavedId(state.project.id);
    } catch (err) {
      setSaveError(err instanceof ApiError ? (err as ApiError).message : "Could not save the project.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <div>
      <div className="mx-auto max-w-page px-4 pt-4 sm:px-6 lg:px-10">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-paper-raised px-3.5 py-2 text-[12px] text-ink-muted">
          <span>This analysis was run without saving (stateless mode).</span>
          {savedId ? (
            <button type="button" className="btn-ghost !py-1.5 text-xs" onClick={() => onOpenPersistent(savedId)}>
              <Check className="h-3.5 w-3.5 text-teal" aria-hidden="true" /> Open saved project
            </button>
          ) : (
            <button type="button" className="btn-ghost !py-1.5 text-xs" onClick={() => void save()} disabled={saving} data-testid="save-as-project">
              {saving ? "Saving…" : "Save as project (enables client sharing)"}
            </button>
          )}
        </div>
        {saveError && <p className="mb-3 text-[12.5px] text-brick">{saveError}</p>}
      </div>
      <AnalysisWorkspace result={result} onOpenBrief={onOpenBrief} onNewRequest={onNewRequest} />
    </div>
  );
}

function LegacyBrief({ result, onBackToAnalysis, onNewRequest }: { result: AnalysisResponse; onBackToAnalysis: () => void; onNewRequest: () => void }) {
  return <BriefEditor result={result} onBackToAnalysis={onBackToAnalysis} onNewRequest={onNewRequest} />;
}

export default function App() {
  const route = useRoute();
  const { path, navigate, params } = route;
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<ApiError | null>(null);
  const [pendingText, setPendingText] = useState("");
  const [pendingUploads, setPendingUploads] = useState<UploadFileItem[]>([]);

  const startPersistent = async (text: string, uploads?: UploadFileItem[]) => {
    setPendingText(text);
    setPendingUploads(uploads || []);
    setCreateError(null);
    setCreating(true);
    try {
      const transcriptFiles = (uploads || []).filter((u) => u.transcript).map((u) => u.file.name);
      const state = await createProject({
        text,
        files: uploads?.map((u) => u.file),
        transcriptFiles: transcriptFiles.length > 0 ? transcriptFiles : undefined,
      });
      setCreating(false);
      navigate(`/projects/${state.project.id}`);
    } catch (err) {
      setCreating(false);
      if (err instanceof ApiError) setCreateError(err);
      else setCreateError(new ApiError(0, { code: "network_error", message: "Could not reach the service.", retryable: true, details: {} }));
    }
  };

  // /c/:token — public client clarification page (no owner chrome).
  if (params.token) {
    return <ClientClarificationPage token={params.token} />;
  }

  // /recover?code=... — validate a recovery code and open the project.
  if (path.startsWith("/recover")) {
    return <RecoverPage navigate={navigate} />;
  }

  // /projects/:id[/brief] — persistent project workspace.
  if (params.projectId) {
    return (
      <div className="min-h-screen bg-paper">
        <AppHeader
          onHome={() => navigate("/")}
          onNewAnalysis={() => navigate("/")}
          showNew
        />
        <main>
          <ProjectPage
            projectId={params.projectId}
            view={params.view === "brief" ? "brief" : "analysis"}
            navigate={navigate}
            onNewRequest={() => navigate("/")}
          />
        </main>
        <footer className="border-t border-line px-4 py-5 text-center text-[11.5px] text-ink-muted sm:px-6">
          BriefReady AI · Team OneCoder · AI proposes, code verifies. Rule-based checks catch common cases and do not replace human review.
        </footer>
      </div>
    );
  }

  // Legacy stateless flow (opt-in via ?legacy=1) keeps POST /api/analyze usable.
  if (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("legacy") === "1") {
    return (
      <div className="min-h-screen bg-paper">
        <LegacyFlow navigate={navigate} />
        <footer className="border-t border-line px-4 py-5 text-center text-[11.5px] text-ink-muted sm:px-6">
          BriefReady AI · Team OneCoder · AI proposes, code verifies.
        </footer>
      </div>
    );
  }

  // Home: request workspace + project list + recovery.
  return (
    <div className="min-h-screen bg-paper">
      <AppHeader onHome={() => navigate("/")} />
      <main>
        {creating ? (
          <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
            <div className="paper-card overflow-hidden" role="status" aria-live="polite" data-testid="creating-project">
              <div className="border-b border-line px-6 py-5">
                <div className="eyebrow mb-1">Preparing your project</div>
                <h1 className="font-display text-[24px] leading-tight text-ink">Reading the sources the way a careful lead would</h1>
                <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-soft">
                  Verifying {pendingUploads.length > 0 ? `${pendingUploads.length} file${pendingUploads.length === 1 ? "" : "s"} and ` : ""}the request text.
                  The analysis opens in your project workspace, where each step is marked complete only when the backend reports it.
                </p>
              </div>
              <div className="flex items-center gap-3 px-6 py-4 text-[13px] text-ink-soft">
                <Spinner className="h-4 w-4 text-teal" /> Preparing sources…
              </div>
              <div className="space-y-2 border-t border-line bg-paper px-6 py-4" aria-hidden="true">
                <Skeleton className="h-3 w-2/3" />
                <Skeleton className="h-3 w-1/2" />
                {pendingText.trim() && (
                  <p className="pt-1 text-[12px] text-ink-muted">
                    {pendingText.trim().slice(0, 140)}
                    {pendingText.trim().length > 140 ? "…" : ""}
                  </p>
                )}
              </div>
            </div>
          </div>
        ) : createError ? (
          <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
            <ErrorState
              error={createError}
              text={pendingText}
              onRetry={() => void startPersistent(pendingText, pendingUploads)}
              onEdit={() => setCreateError(null)}
            />
          </div>
        ) : (
          <div className="animate-fade-up">
            <HomePage navigate={navigate} onStartAnalysis={(text, uploads) => void startPersistent(text, uploads)} />
          </div>
        )}
      </main>
      <footer className="border-t border-line px-4 py-5 text-center text-[11.5px] text-ink-muted sm:px-6">
        BriefReady AI · Team OneCoder · AI proposes, code verifies. Rule-based checks catch common cases and do not replace human review.
      </footer>
    </div>
  );
}

function RecoverPage({ navigate }: { navigate: (to: string) => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);

  useEffect(() => {
    const url = new URLSearchParams(window.location.search).get("code");
    if (url) setCode(url);
  }, []);

  const submit = async () => {
    const value = code.trim();
    if (!value) {
      setError("Paste the project recovery code first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await recoverProjects(value);
      setOwnerKey(value);
      if (res.projects.length === 1) {
        navigate(`/projects/${res.projects[0].id}`);
      } else {
        setProjects(res.projects);
      }
    } catch (err) {
      setError(err instanceof ApiError ? (err as ApiError).message : "That recovery code could not be verified.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-paper">
      <AppHeader onHome={() => navigate("/")} />
      <main className="mx-auto max-w-xl px-4 py-10 sm:px-6 sm:py-14">
        <div className="paper-card overflow-hidden">
          <div className="border-b border-line px-6 py-5">
            <div className="eyebrow mb-1">Recover a project</div>
            <h1 className="font-display text-[26px] leading-tight text-ink">Open your project on this device</h1>
            <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-soft">
              Paste the recovery code shown in your project’s “Recovery code” panel. It is the only key to the project — keep it private.
            </p>
          </div>
          <div className="px-6 py-5">
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void submit();
                }}
                placeholder="Paste recovery code"
                aria-label="Recovery code"
                className="field min-w-0 flex-1 font-mono text-[12.5px]"
                data-testid="recover-code-input"
              />
              <button type="button" className="btn-primary shrink-0" onClick={() => void submit()} disabled={busy} data-testid="recover-submit">
                {busy ? <Spinner className="h-3.5 w-3.5" /> : null}
                {busy ? "Checking…" : "Open project"}
              </button>
            </div>
            {error && (
              <Notice tone="error" className="mt-2">
                {error}
              </Notice>
            )}
            {projects && (
              <ul className="mt-4 space-y-2">
                {projects.map((p) => (
                  <li key={p.id}>
                    <button type="button" className="btn-ghost w-full justify-between" onClick={() => navigate(`/projects/${p.id}`)}>
                      <span className="truncate">{p.title}</span>
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="flex items-start gap-2 border-t border-line bg-paper px-6 py-3 text-[12px] leading-relaxed text-ink-muted">
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber" aria-hidden="true" />
            <span>Anyone with this code can manage the project. You can replace it at any time from the project page.</span>
          </div>
        </div>
      </main>
    </div>
  );
}
