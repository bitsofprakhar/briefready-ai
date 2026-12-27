export const PIPELINE_STAGES: { stage: string; label: string }[] = [
  { stage: "input_processing", label: "Understanding the request" },
  { stage: "ai_extraction", label: "Extracting requirements" },
  { stage: "evidence_validation", label: "Checking evidence and meaning" },
  { stage: "requirement_intelligence", label: "Detecting gaps and decisions" },
  { stage: "question_generation", label: "Preparing clarification questions" },
  { stage: "brief_generation", label: "Preparing the brief" },
];
