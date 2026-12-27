import { Check, CircleDot, FileCheck2, MessageSquareText, Search, Sparkles } from "lucide-react";
import type { ProjectState } from "../types/analysis";
import { computeWorkflow, type WorkflowStepKey } from "../utils/workflow";

const ICONS: Record<WorkflowStepKey, React.ReactNode> = {
  analyse: <Search className="h-3.5 w-3.5" aria-hidden="true" />,
  clarify: <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />,
  resolve: <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />,
  finalize: <FileCheck2 className="h-3.5 w-3.5" aria-hidden="true" />,
};

export function WorkflowBar({
  state,
  view,
  onGo,
}: {
  state: ProjectState;
  view: "analysis" | "brief";
  onGo: (step: WorkflowStepKey) => void;
}) {
  const { steps, current, viewing } = computeWorkflow(state, view);
  const canGo: Record<WorkflowStepKey, boolean> = {
    analyse: Boolean(state.analysis),
    clarify: Boolean(state.analysis) && state.questions.length > 0,
    resolve: Boolean(state.analysis) && state.rounds.length > 0,
    finalize: Boolean(state.analysis),
  };

  return (
    <nav aria-label="Workflow" className="mb-4" data-testid="workflow-bar" data-current-step={current}>
      <ol className="paper-card grid grid-cols-2 gap-px overflow-hidden bg-line sm:grid-cols-4">
        {steps.map((s, i) => {
          const isCurrent = s.state === "current";
          const isViewing = viewing === s.key;
          const interactive = canGo[s.key] && !isCurrent && !isViewing;
          const inner = (
            <>
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold ${
                  s.state === "done"
                    ? "border-teal bg-teal text-paper"
                    : isCurrent
                      ? "border-ink bg-ink text-paper"
                      : "border-line bg-paper text-ink-faint"
                }`}
              >
                {s.state === "done" ? <Check className="h-3.5 w-3.5" strokeWidth={3} aria-hidden="true" /> : ICONS[s.key]}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[13px] font-semibold leading-tight text-ink">
                  <span className="font-mono text-[10.5px] font-normal text-ink-faint">{i + 1}</span>
                  {s.label}
                  {isCurrent && <CircleDot className="h-3 w-3 text-teal" aria-hidden="true" />}
                  {isViewing && !isCurrent && <span className="rounded bg-paper-sunk px-1 py-0.5 text-[9.5px] font-medium uppercase tracking-[0.06em] text-ink-muted">Viewing</span>}
                </span>
                <span className="mt-0.5 block truncate text-[11.5px] leading-snug text-ink-muted" title={s.hint}>
                  {s.hint}
                </span>
              </span>
            </>
          );
          return (
            <li key={s.key} className={`bg-paper-raised ${isCurrent ? "shadow-[inset_0_-2px_0_0_#0E6F66]" : ""}`} aria-current={isCurrent ? "step" : undefined}>
              {interactive ? (
                <button
                  type="button"
                  onClick={() => onGo(s.key)}
                  className="flex w-full items-start gap-2.5 px-3 py-2.5 text-left transition hover:bg-paper focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal"
                  data-testid={`workflow-step-${s.key}`}
                >
                  {inner}
                </button>
              ) : (
                <div className="flex w-full items-start gap-2.5 px-3 py-2.5" data-testid={`workflow-step-${s.key}`}>
                  {inner}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
