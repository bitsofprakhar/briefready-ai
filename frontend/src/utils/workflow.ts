import type { ProjectState } from "../types/analysis";

export type WorkflowStepKey = "analyse" | "clarify" | "resolve" | "finalize";

interface StepInfo {
  key: WorkflowStepKey;
  label: string;
  hint: string;
  state: "done" | "current" | "upcoming";
}

/**
 * Lightweight workflow indicator derived ONLY from existing project state (no new backend calls,
 * no invented percentages):
 *   Analyse  — an analysis exists.
 *   Clarify  — questions have been shared with the client (a round exists) or there is nothing to ask.
 *   Resolve  — every shared question is resolved/withdrawn and no contradiction or unclear item remains.
 *   Finalize — the brief is ready to review, edit and send.
 */
export function computeWorkflow(state: ProjectState, view: "analysis" | "brief"): { steps: StepInfo[]; current: WorkflowStepKey; viewing: WorkflowStepKey } {
  const analysis = state.analysis;
  const questions = state.questions;
  const rounds = state.rounds;
  const hasAnalysis = Boolean(analysis);
  const analysed = state.analysis_status === "completed" && hasAnalysis;
  const running = state.analysis_status === "queued" || state.analysis_status === "running";

  const openQuestions = questions.filter((q) => q.status === "pending" || q.status === "needs_further_clarification");
  const sharedWaiting = questions.filter((q) => q.status === "shared" || q.status === "answered" || q.status === "under_review");
  const contradictions = analysis?.contradictions?.length ?? 0;
  const unclear = analysis?.unclear_requirements?.length ?? 0;

  const clarifyDone = rounds.length > 0 || (analysed && questions.length === 0);
  const resolveDone =
    analysed &&
    clarifyDone &&
    sharedWaiting.length === 0 &&
    openQuestions.length === 0 &&
    contradictions === 0 &&
    unclear === 0;

  // The real stage is derived only from project state. Viewing the brief does not mean the work is
  // resolved, so the brief view never marks earlier stages as done.
  let current: WorkflowStepKey = "analyse";
  if (analysed || running) {
    if (!clarifyDone) current = "clarify";
    else if (!resolveDone) current = "resolve";
    else current = "finalize";
  }
  const viewing: WorkflowStepKey = view === "brief" && analysed ? "finalize" : current;

  const order: WorkflowStepKey[] = ["analyse", "clarify", "resolve", "finalize"];
  const doneMap: Record<WorkflowStepKey, boolean> = {
    analyse: analysed,
    clarify: clarifyDone && analysed,
    resolve: resolveDone,
    finalize: false,
  };
  const idx = order.indexOf(current);
  const steps = order.map((key, i) => {
    // A stage is "done" only when it is complete AND we have genuinely moved past it.
    const isDone = doneMap[key] && i < idx;
    const stateVal: StepInfo["state"] = isDone ? "done" : i === idx ? "current" : "upcoming";
    const labels: Record<WorkflowStepKey, { label: string; hint: string }> = {
      analyse: {
        label: "Analyse",
        hint: analysed ? "Sources extracted and verified" : running ? "Analysis in progress" : "Add a request to begin",
      },
      clarify: {
        label: "Clarify",
        hint: clarifyDone
          ? rounds.length > 0
            ? `Round${rounds.length === 1 ? "" : "s"} shared with the client`
            : "No questions to ask"
          : `${openQuestions.length + sharedWaiting.length} question${openQuestions.length + sharedWaiting.length === 1 ? "" : "s"} to send to the client`,
      },
      resolve: {
        label: "Resolve",
        hint: resolveDone
          ? "Every issue is resolved"
          : !clarifyDone
            ? "After the client answers"
            : sharedWaiting.length > 0
              ? `${sharedWaiting.length} awaiting the client${openQuestions.length > 0 ? ` · ${openQuestions.length} still to send` : ""}`
              : openQuestions.length > 0
                ? `${openQuestions.length} still to send`
                : contradictions > 0
                  ? `${contradictions} contradiction${contradictions === 1 ? "" : "s"} open`
                  : `${unclear} item${unclear === 1 ? "" : "s"} need clarification`,
      },
      finalize: {
        label: "Finalize",
        hint: resolveDone || clarifyDone ? "Review, edit and send the brief" : "After clarification",
      },
    };
    return { key, ...labels[key], state: stateVal, done: isDone };
  });
  return { steps, current, viewing };
}
