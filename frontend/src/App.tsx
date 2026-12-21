import { AlertTriangle, ArrowLeft, Check, CircleDashed, Clock, RefreshCw, ShieldAlert, WifiOff } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AppHeader } from "./components/AppHeader";
import { AnalysisWorkspace } from "./components/AnalysisWorkspace";
import { BriefEditor } from "./pages/BriefEditor";
import { RequestWorkspace } from "./pages/RequestWorkspace";
import { PIPELINE_STAGES, useAnalysis } from "./hooks/useAnalysis";
import { useHealth } from "./hooks/useHealth";
import type { ApiError, StageReport } from "./types/analysis";

type Screen = "input" | "analyzing" | "analysis" | "brief";

export default function App() {
  const { state, analyze, cancel, reset } = useAnalysis();
  const { health, checked } = useHealth();
  const [screen, setScreen] = useState<Screen>("input");
  const [lastText, setLastText] = useState("");

  // Derive the visible screen from analysis state (no manual stage jumping).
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
    <div className="min-h-screen bg-paper">
      <AppHeader
        onHome={newRequest}
        onNewAnalysis={screen !== "input" && screen !== "analyzing" ? newRequest : undefined}
        showNew={screen === "analysis" || screen === "brief"}
      />

      <main>
        <AnimatePresence mode="wait">
          {screen === "input" && (
            <motion.div key="input" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
              <RequestWorkspace
                initialText={lastText}
                maxChars={maxChars}
                health={health}
                healthChecked={checked}
                errorMessage={state.error && state.error.code !== "network_error" ? null : null}
                onSubmit={startAnalysis}
              />
            </motion.div>
          )}

          {screen === "analyzing" && (
            <motion.div key="analyzing" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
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
            </motion.div>
          )}

          {screen === "analysis" && state.result && (
            <motion.div key="analysis" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
              <AnalysisWorkspace
                result={state.result}
                onOpenBrief={() => setScreen("brief")}
                onNewRequest={newRequest}
              />
            </motion.div>
          )}

          {screen === "brief" && state.result && (
            <motion.div key="brief" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
              <BriefEditor result={state.result} onBackToAnalysis={() => setScreen("analysis")} onNewRequest={newRequest} />
            </motion.div>
          )}
        </AnimatePresence>
      </main>

      <footer className="border-t border-line px-4 py-5 text-center text-[11.5px] text-ink-muted sm:px-6">
        BriefReady AI · Team OneCoder · AI proposes, code verifies. Rule-based checks catch common cases and do not replace human review.
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------------ Analyzing */

function AnalyzingState({
  completed,
  activeStage,
  onCancel,
  text,
}: {
  completed: StageReport[];
  activeStage: string | null;
  onCancel: () => void;
  text: string;
}) {
  const doneStages = new Set(completed.map((s) => s.stage));
  const lastDone = completed[completed.length - 1];

  return (
    <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="paper-card overflow-hidden">
        <div className="border-b border-line px-6 py-5">
          <div className="mb-2 flex items-center gap-2 text-[11.5px] font-medium uppercase tracking-[0.14em] text-ink-muted">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-teal opacity-60" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-teal" />
            </span>
            Analysis in progress
          </div>
          <h1 className="font-display text-[26px] leading-tight text-ink">Reading the request the way a careful lead would</h1>
          <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-soft">
            Each step below is marked complete only when the backend reports it finished. Nothing here is a simulated progress bar.
          </p>
        </div>

        <ol className="px-6 py-5">
          {PIPELINE_STAGES.map((s, i) => {
            const isDone = doneStages.has(s.stage);
            const isActive = !isDone && activeStage === s.stage;
            const report = completed.find((c) => c.stage === s.stage);
            return (
              <li key={s.stage} className="relative flex gap-3.5 pb-5 last:pb-0" aria-current={isActive ? "step" : undefined}>
                {i < PIPELINE_STAGES.length - 1 && (
                  <span className={`absolute left-[11px] top-6 h-[calc(100%-12px)] w-px ${isDone ? "bg-teal/40" : "bg-line"}`} aria-hidden="true" />
                )}
                <span className="relative z-10 mt-0.5 flex h-[23px] w-[23px] shrink-0 items-center justify-center rounded-full border bg-paper-raised">
                  {isDone ? (
                    <motion.span initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="flex h-[23px] w-[23px] items-center justify-center rounded-full bg-teal text-paper">
                      <Check className="h-3.5 w-3.5" strokeWidth={3} aria-hidden="true" />
                    </motion.span>
                  ) : isActive ? (
                    <CircleDashed className="h-[18px] w-[18px] animate-spin text-teal [animation-duration:2.4s]" aria-hidden="true" />
                  ) : (
                    <span className="h-1.5 w-1.5 rounded-full bg-line-strong" aria-hidden="true" />
                  )}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <span className={`text-[14px] font-medium ${isDone ? "text-ink" : isActive ? "text-ink" : "text-ink-faint"}`}>{s.label}</span>
                    {isDone && report && (
                      <span className="text-[11px] tabular-nums text-ink-muted">
                        {(report.duration_ms / 1000).toFixed(1)}s
                      </span>
                    )}
                  </div>
                  {isDone && report?.detail && (
                    <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                      {report.detail}
                    </motion.p>
                  )}
                  {isActive && s.stage === "ai_extraction" && (
                    <p className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                      The AI is reading the masked request and proposing requirements with exact quotes. This is usually the longest step.
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>

        {lastDone && (
          <div className="border-t border-line bg-paper px-6 py-3 text-[12px] text-ink-muted">
            Last completed step: <span className="font-medium text-ink-soft">{lastDone.label}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-6 py-4">
          <p className="max-w-xs text-[12px] leading-relaxed text-ink-muted">
            {text.trim().slice(0, 90)}
            {text.trim().length > 90 ? "…" : ""}
          </p>
          <button type="button" className="btn-ghost" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </motion.div>
    </div>
  );
}

/* ------------------------------------------------------------------ Error states */

const ERROR_TITLES: Record<string, string> = {
  invalid_input: "That request could not be analysed",
  input_too_large: "The request is too long",
  network_error: "Connection problem",
  ai_not_configured: "AI service not configured",
  ai_extraction_failed: "The AI extraction failed",
  ai_rate_limited: "AI rate limit reached",
  ai_timeout: "The AI took too long",
  ai_unavailable: "The AI service is unavailable",
  ai_invalid_response: "The AI returned an unreadable response",
  rate_limited: "Too many requests",
  unexpected_response: "Unexpected response",
  internal_error: "Something went wrong on our side",
};

function errorIcon(code: string) {
  if (code === "network_error" || code === "ai_unavailable" || code === "ai_timeout") return <WifiOff className="h-5 w-5" aria-hidden="true" />;
  if (code === "ai_rate_limited" || code === "rate_limited") return <Clock className="h-5 w-5" aria-hidden="true" />;
  if (code === "ai_not_configured") return <ShieldAlert className="h-5 w-5" aria-hidden="true" />;
  return <AlertTriangle className="h-5 w-5" aria-hidden="true" />;
}

function ErrorState({
  error,
  text,
  onRetry,
  onEdit,
}: {
  error: ApiError;
  text: string;
  onRetry: () => void;
  onEdit: () => void;
}) {
  const [wait, setWait] = useState<number>(error.retryAfter ?? 0);

  useEffect(() => {
    if (wait <= 0) return;
    const t = window.setInterval(() => setWait((w) => Math.max(0, w - 1)), 1000);
    return () => window.clearInterval(t);
  }, [wait]);

  const title = ERROR_TITLES[error.code] ?? "The analysis could not be completed";
  const canRetry = error.retryable !== false && wait <= 0;
  const hints: Record<string, string> = {
    network_error: "Check your internet connection. Your request text is kept below — nothing was lost.",
    ai_rate_limited: "The AI provider is throttling requests right now. Wait a few seconds and retry.",
    ai_timeout: "The AI provider did not answer in time. Retrying usually works.",
    ai_unavailable: "The AI provider is having a temporary outage. Try again in a moment.",
    ai_not_configured: "An administrator needs to set GEMINI_API_KEY on the backend. Your text is preserved.",
    ai_invalid_response: "The AI returned output that did not match the expected structure. Retry to get a fresh response.",
    rate_limited: "You have made several analyses in a short time. Wait for the countdown, then retry.",
    input_too_large: "Shorten the request or split it into two analyses.",
    invalid_input: "Edit the request and try again.",
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6 sm:py-16">
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="paper-card overflow-hidden" role="alert">
        <div className="flex items-start gap-3.5 border-b border-brick-line bg-brick-soft/60 px-6 py-5">
          <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-brick-line bg-paper-raised text-brick">
            {errorIcon(error.code)}
          </span>
          <div className="min-w-0">
            <div className="eyebrow !text-brick">Analysis stopped · {error.code.replace(/_/g, " ")}</div>
            <h1 className="mt-1 font-display text-[24px] leading-tight text-ink">{title}</h1>
          </div>
        </div>

        <div className="px-6 py-5">
          <p className="text-[14.5px] leading-relaxed text-ink">{error.message}</p>
          {hints[error.code] && <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">{hints[error.code]}</p>}
          {error.code === "invalid_input" && typeof error.details.min_chars === "number" && (
            <p className="mt-2 text-[13px] text-ink-muted">Minimum length: {String(error.details.min_chars)} characters.</p>
          )}
          {error.code === "input_too_large" && typeof error.details.max_chars === "number" && (
            <p className="mt-2 text-[13px] text-ink-muted">Maximum length: {String(error.details.max_chars)} characters.</p>
          )}

          <div className="mt-4">
            <div className="eyebrow mb-1.5">Your request — kept safe</div>
            <pre className="thin-scroll max-h-48 overflow-y-auto whitespace-pre-wrap rounded-lg border border-line bg-paper px-3.5 py-3 font-sans text-[13px] leading-relaxed text-ink-soft">
              {text}
            </pre>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-paper px-6 py-4">
          <button type="button" className="btn-ghost" onClick={onEdit}>
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Edit request
          </button>
          <button type="button" className="btn-primary" onClick={onRetry} disabled={!canRetry} data-testid="retry-button">
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {wait > 0 ? `Retry in ${wait}s` : error.retryable === false ? "Retry" : "Retry analysis"}
          </button>
        </div>
      </motion.div>
    </div>
  );
}
