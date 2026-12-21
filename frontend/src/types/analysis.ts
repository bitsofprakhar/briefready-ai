// Types mirror the FastAPI Pydantic response models (backend/app/schemas/analysis.py).

export type FinalClassification = "confirmed" | "unclear" | "missing";
export type QuoteStatus = "verified" | "normalized" | "partial" | "fabricated" | "absent" | "not_applicable";
export type Priority = "blocker" | "high" | "medium";

export interface EvidenceSpan {
  start: number;
  end: number;
  text: string;
}

export interface Requirement {
  id: string;
  title: string;
  description: string;
  category: string;
  proposed_classification: string;
  final_classification: FinalClassification;
  source_quote: string;
  quote_status: QuoteStatus;
  evidence: EvidenceSpan[];
  constraints: string[];
  rationale: string;
  classification_reasons: string[];
  is_inferred: boolean;
  ambiguity_terms: string[];
  review_flags: string[];
}

export interface MissingDecision {
  id: string;
  key: string;
  title: string;
  category: string;
  description: string;
  why_it_matters: string;
  priority: Priority;
  suggested_question: string;
  related_requirement_ids: string[];
  source: "template" | "validation";
}

export interface Contradiction {
  id: string;
  title: string;
  description: string;
  quote_a: string;
  quote_b: string;
  evidence_a: EvidenceSpan | null;
  evidence_b: EvidenceSpan | null;
  severity: Priority;
  related_requirement_ids: string[];
  detected_by: "ai" | "rules" | "both";
}

export interface ClarificationQuestion {
  id: string;
  priority: Priority;
  kind: "unclear_requirement" | "contradiction" | "missing_decision" | "open_question";
  question: string;
  why_it_matters: string;
  related_requirement_ids: string[];
  related_decision_id: string;
  source_quotes: string[];
}

export interface Deliverable {
  id: string;
  title: string;
  description: string;
  included: boolean;
  source_requirement_ids: string[];
  note: string;
}

export interface Recommendation {
  id: string;
  title: string;
  description: string;
  category: string;
  priority: Priority;
  rationale: string;
  related_decision_id: string;
}

export interface Exclusion {
  id: string;
  title: string;
  description: string;
  source_quote: string;
  quote_status: QuoteStatus;
  evidence: EvidenceSpan[];
}

export interface Preference {
  aspect: string;
  value: string;
  source_quote: string;
  quote_status: QuoteStatus;
  vague?: boolean;
  vague_terms?: string[];
}

export interface BudgetInfo {
  mentioned: boolean;
  amount_text: string;
  amount_min: number | null;
  amount_max: number | null;
  currency: string;
  currency_verified?: boolean;
  is_flexible: boolean;
  is_flexible_verified?: boolean;
  notes: string;
  source_quote: string;
  quote_status: QuoteStatus;
  evidence: EvidenceSpan[];
  review_notes: string[];
}

export interface TimelineInfo {
  mentioned: boolean;
  deadline_text: string;
  deadline_iso: string;
  duration_text: string;
  is_fixed: boolean;
  is_fixed_verified?: boolean;
  is_event_anchored?: boolean;
  notes: string;
  source_quote: string;
  quote_status: QuoteStatus;
  evidence: EvidenceSpan[];
  review_notes: string[];
}

export interface Integration {
  id: string;
  name: string;
  purpose: string;
  source_quote: string;
  quote_status: QuoteStatus;
  evidence: EvidenceSpan[];
}

export interface Constraint {
  id: string;
  title: string;
  description: string;
  source_quote: string;
  quote_status: QuoteStatus;
  evidence: EvidenceSpan[];
}

export interface ValidationWarning {
  code: string;
  message: string;
  severity: "info" | "warning" | "error";
  related_id: string;
}

export interface ProjectInfo {
  title: string;
  project_type: string;
  project_type_label: string;
  project_type_reason: string;
  objective: string;
  objective_verified: boolean;
  summary: string;
  template_key: string;
  template_name: string;
}

export interface InputStats {
  characters: number;
  words: number;
  masked_total: number;
  masked_counts: Record<string, number>;
  injection_signals: number;
}

export interface StageReport {
  stage: string;
  label: string;
  status: "completed" | "skipped" | "failed";
  duration_ms: number;
  detail: string;
}

export interface ExtractionMeta {
  model: string;
  attempts: number;
  duration_ms: number;
  repaired_json: boolean;
}

export interface BriefDocument {
  title: string;
  markdown: string;
}

export interface AnalysisResponse {
  request_id: string;
  original_request: string;
  project: ProjectInfo;
  confirmed_requirements: Requirement[];
  unclear_requirements: Requirement[];
  missing_decisions: MissingDecision[];
  contradictions: Contradiction[];
  exclusions: Exclusion[];
  deliverables: Deliverable[];
  recommendations: Recommendation[];
  questions: ClarificationQuestion[];
  design_preferences: Preference[];
  budget: BudgetInfo;
  timeline: TimelineInfo;
  integrations: Integration[];
  constraints: Constraint[];
  brief: BriefDocument;
  validation_warnings: ValidationWarning[];
  stages: StageReport[];
  input_stats: InputStats;
  extraction_meta: ExtractionMeta;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  ai_configured: boolean;
  model: string;
  max_input_chars: number;
  rate_limit_per_minute: number;
}

export interface ApiErrorDetail {
  code: string;
  message: string;
  retryable: boolean;
  details: Record<string, unknown>;
}

export class ApiError extends Error {
  code: string;
  status: number;
  retryable: boolean;
  details: Record<string, unknown>;
  retryAfter?: number;

  constructor(status: number, detail: ApiErrorDetail, retryAfter?: number) {
    super(detail.message);
    this.name = "ApiError";
    this.status = status;
    this.code = detail.code;
    this.retryable = detail.retryable;
    this.details = detail.details || {};
    this.retryAfter = retryAfter;
  }
}
