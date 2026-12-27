import { Check, CircleDashed } from "lucide-react";
import { motion } from "framer-motion";
import type { StageReport } from "../types/analysis";
import { PIPELINE_STAGE_LIST } from "../hooks/useProject";

interface Props {
  completed: StageReport[];
  title?: string;
  subtitle?: string;
  footer?: React.ReactNode;
}

/** Honest stage progress: a stage is marked complete only when the backend reports it. */
export function AnalyzingPanel({ completed, title, subtitle, footer }: Props) {
  const doneStages = new Set(completed.map((s) => s.stage));
  const nextStage = PIPELINE_STAGE_LIST.find((s) => !doneStages.has(s.stage))?.stage ?? null;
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
          <h1 className="font-display text-[26px] leading-tight text-ink">{title ?? "Reading the request the way a careful lead would"}</h1>
          <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-soft">
            {subtitle ?? "Each step below is marked complete only when the backend reports it finished. Nothing here is a simulated progress bar."}
          </p>
        </div>

        <ol className="px-6 py-5">
          {PIPELINE_STAGE_LIST.map((s, i) => {
            const isDone = doneStages.has(s.stage);
            const isActive = !isDone && nextStage === s.stage;
            const report = completed.find((c) => c.stage === s.stage);
            return (
              <li key={s.stage} className="relative flex gap-3.5 pb-5 last:pb-0" aria-current={isActive ? "step" : undefined}>
                {i < PIPELINE_STAGE_LIST.length - 1 && (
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
                    <span className={`text-[14px] font-medium ${isDone || isActive ? "text-ink" : "text-ink-faint"}`}>{s.label}</span>
                    {isDone && report && <span className="text-[11px] tabular-nums text-ink-muted">{(report.duration_ms / 1000).toFixed(1)}s</span>}
                  </div>
                  {isDone && report?.detail && (
                    <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                      {report.detail}
                    </motion.p>
                  )}
                  {isActive && s.stage === "ai_extraction" && (
                    <p className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                      The AI is reading the masked sources and proposing requirements with exact quotes. This is usually the longest step.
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

        {footer && <div className="border-t border-line px-6 py-4">{footer}</div>}
      </motion.div>
    </div>
  );
}
