import { useCallback, useRef, useState } from "react";
import { analyzeRequest } from "../services/api";
import { ApiError, type AnalysisResponse, type StageReport } from "../types/analysis";

export type AnalysisStatus = "idle" | "analyzing" | "success" | "error";

export const PIPELINE_STAGES: { stage: string; label: string }[] = [
  { stage: "input_processing", label: "Understanding the request" },
  { stage: "ai_extraction", label: "Extracting requirements" },
  { stage: "evidence_validation", label: "Checking evidence and meaning" },
  { stage: "requirement_intelligence", label: "Detecting gaps and decisions" },
  { stage: "question_generation", label: "Preparing clarification questions" },
  { stage: "brief_generation", label: "Preparing the brief" },
];

export interface AnalysisState {
  status: AnalysisStatus;
  /** Stages reported as completed by the BACKEND (never simulated). */
  completedStages: StageReport[];
  activeStage: string | null;
  result: AnalysisResponse | null;
  error: ApiError | null;
  submittedText: string;
}

const initialState: AnalysisState = {
  status: "idle",
  completedStages: [],
  activeStage: null,
  result: null,
  error: null,
  submittedText: "",
};

export function useAnalysis() {
  const [state, setState] = useState<AnalysisState>(initialState);
  const abortRef = useRef<AbortController | null>(null);

  const analyze = useCallback(async (text: string) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setState({
      status: "analyzing",
      completedStages: [],
      activeStage: PIPELINE_STAGES[0].stage,
      result: null,
      error: null,
      submittedText: text,
    });

    try {
      const result = await analyzeRequest(
        text,
        {
          onStage: (stage: StageReport) => {
            setState((prev) => {
              if (prev.status !== "analyzing") return prev;
              const completed = [...prev.completedStages.filter((s) => s.stage !== stage.stage), stage];
              const next = PIPELINE_STAGES.find((p) => !completed.some((c) => c.stage === p.stage));
              return { ...prev, completedStages: completed, activeStage: next ? next.stage : null };
            });
          },
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setState((prev) => ({
        ...prev,
        status: "success",
        result,
        activeStage: null,
        completedStages: result.stages.length ? result.stages : prev.completedStages,
      }));
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      const apiError =
        err instanceof ApiError
          ? err
          : new ApiError(0, {
              code: "unexpected_error",
              message: "Something unexpected went wrong while analysing the request. Please retry.",
              retryable: true,
              details: {},
            });
      setState((prev) => ({ ...prev, status: "error", error: apiError, activeStage: null }));
    }
  }, []);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    setState((prev) => ({ ...initialState, submittedText: prev.submittedText }));
  }, []);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setState(initialState);
  }, []);

  return { state, analyze, cancel, reset };
}
