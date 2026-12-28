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
  detected_by: "ai" | "rules" | "both" | "semantic";
  source_a_id?: string;
  source_a_label?: string;
  source_b_id?: string;
  source_b_label?: string;
  explanation?: string;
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

// --------------------------------------------------------------------------- Round 3: persistent projects

export interface SourceSummary {
  id: string;
  kind: "text" | "pdf" | "docx" | "image" | "transcript" | "clarification_answer" | string;
  label: string;
  text?: string;
  char_count?: number;
  status?: string;
  meta?: Record<string, unknown>;
  created_at?: string;
}

export interface EvidenceSpanV3 extends EvidenceSpan {
  source_id?: string;
  source_label?: string;
  source_kind?: string;
  location_label?: string;
  page_number?: number | null;
  speaker?: string;
  image_ref?: string;
}

export interface RequirementV3 extends Requirement {
  source_id?: string;
  source_label?: string;
  stable_key?: string;
  semantic_checks?: SemanticCheck[];
  superseded_by?: string;
  evidence: EvidenceSpanV3[];
}

export interface SemanticCheck {
  check_id: string;
  claim: string;
  evidence_quote: string;
  source_id: string;
  relation: "entails" | "contradicts" | "not_entailed" | "uncertain";
  confidence: number;
  optional: boolean;
  explanation: string;
  method: "rules" | "ai";
}

export interface AnalysisResponseV3 extends Omit<AnalysisResponse, "confirmed_requirements" | "unclear_requirements"> {
  confirmed_requirements: RequirementV3[];
  unclear_requirements: RequirementV3[];
  sources?: SourceSummary[];
  analysis_version?: number;
  clarification_context?: string;
}

export interface ProjectQuestion {
  id: string;
  question_key: string;
  priority: Priority;
  kind: ClarificationQuestion["kind"];
  question: string;
  why_it_matters: string;
  related_requirement_ids: string[];
  related_decision_key: string;
  source_quotes: string[];
  status: string;
  round_id: string;
  round_number: number | null;
  resolution_summary: string;
  answer_text: string;
}

export interface ShareTokenInfo {
  id: string;
  round_id: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  revoked_reason: string;
  active: boolean;
  validity_days?: number;
  use_count: number;
  last_accessed_at: string | null;
}

export interface RoundQuestionInfo {
  id: string;
  round_id: string;
  question_id: string;
  status: string;
  priority: Priority;
  kind: ClarificationQuestion["kind"];
  question: string;
  why_it_matters: string;
  related_requirement_ids: string[];
  related_decision_key: string;
  source_quotes: string[];
  resolution_summary: string;
  resolved_at: string | null;
  updated_at: string;
  answer_text: string;
  answered_at: string | null;
  locked?: boolean;
  answer_revision?: number;
}

export interface ClarificationRoundInfo {
  id: string;
  round_number: number;
  status: string;
  context_message: string;
  created_at: string;
  closed_at: string | null;
  questions: RoundQuestionInfo[];
  share_tokens: ShareTokenInfo[];
  progress?: RoundProgress;
  server_time?: string;
  share_url?: string;
  share_path?: string;
  token?: string;
}

export interface RoundProgress {
  answered: number;
  resolved: number;
  needs_further_clarification: number;
  total: number;
}

export interface ClarificationProgress {
  responses_received: number;
  questions_resolved: number;
  questions_total: number;
  needs_further_clarification: number;
  awaiting_responses: number;
  not_shared: number;
  unanswered: number;
  status:
    | "no_questions"
    | "awaiting_responses"
    | "partially_answered"
    | "revalidation_in_progress"
    | "all_responses_received"
    | "further_clarification_required"
    | "partially_resolved"
    | "fully_resolved"
    | string;
  status_label: string;
  responses_complete: boolean;
  fully_resolved: boolean;
}

export interface BriefReadiness {
  ready: boolean;
  blocking_decisions: number;
  unresolved_questions: number;
  missing_decisions?: number;
  contradictions?: number;
  unclear_requirements?: number;
  label: string;
  detail: string;
}

export interface BriefVersionInfo {
  id: string;
  version_number: number;
  title: string;
  source: "generated" | "manual_edit" | "regenerated" | string;
  status: "current" | "pending_review" | "superseded" | string;
  parent_version_id: string | null;
  base_version_id: string | null;
  content_hash: string;
  created_at: string;
  analysis_id: string | null;
  markdown?: string;
}

export interface ProjectSummary {
  id: string;
  title: string;
  project_type: string;
  status: string;
  updated_at: string;
  created_at: string;
  source_count: number;
  confirmed_count: number;
  question_count: number;
}

export interface ProjectState {
  project: {
    id: string;
    title: string;
    project_type: string;
    version: number;
    current_analysis_id: string | null;
    current_brief_version_id: string | null;
    created_at: string;
    updated_at: string;
  };
  analysis_id: string | null;
  analysis_status: "none" | "queued" | "running" | "completed" | "failed" | "interrupted" | string;
  analysis_version: number;
  analysis_error: { code: string; message: string } | null;
  analysis: AnalysisResponseV3 | null;
  sources: SourceSummary[];
  questions: ProjectQuestion[];
  rounds: ClarificationRoundInfo[];
  brief_versions: BriefVersionInfo[];
  current_brief: BriefVersionInfo | null;
  pending_brief: BriefVersionInfo | null;
  share_tokens: ShareTokenInfo[];
  clarification?: ClarificationProgress;
  brief_readiness?: BriefReadiness;
  server_time?: string;
  owner_key?: string;
}

export interface ProjectEvent {
  id: number;
  type: string;
  project_id: string;
  round_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ClientRoundQuestion {
  question_id: string;
  status: string;
  priority: Priority;
  kind: ClarificationQuestion["kind"];
  question: string;
  why_it_matters: string;
  context_quotes: string[];
  answer_text: string;
  resolution_summary: string;
  locked?: boolean;
  answered_at?: string | null;
  resolved?: boolean;
  needs_follow_up?: boolean;
  under_review?: boolean;
}

export interface ClientRoundView {
  project_title: string;
  round_number: number;
  status: string;
  context_message: string;
  expires_at: string;
  validity_days?: number;
  server_time?: string;
  questions: ClientRoundQuestion[];
  progress: { answered: number; total: number };
  resolution?: { resolved: number; needs_follow_up: number; under_review: number; remaining: number };
}
