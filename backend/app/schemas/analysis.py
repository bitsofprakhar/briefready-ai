"""Public API schemas: validated requirements, decisions, questions, brief and responses."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class FinalClassification(str, Enum):
    CONFIRMED = "confirmed"
    UNCLEAR = "unclear"
    MISSING = "missing"


class QuoteStatus(str, Enum):
    VERIFIED = "verified"          # exact match in the original request
    NORMALIZED = "normalized"      # matched after whitespace/case/quote normalisation only
    PARTIAL = "partial"            # only a fragment of the quote exists in the request
    FABRICATED = "fabricated"      # quote not found at all
    ABSENT = "absent"              # model provided no quote (inferred claim)
    NOT_APPLICABLE = "not_applicable"  # e.g. missing decisions have no source quote


class Priority(str, Enum):
    BLOCKER = "blocker"
    HIGH = "high"
    MEDIUM = "medium"


class EvidenceSpan(BaseModel):
    start: int
    end: int
    text: str
    # Round 3 provenance (optional defaults keep single-source Round 2 responses unchanged)
    source_id: str = ""
    source_label: str = ""
    source_kind: str = ""
    location_label: str = ""
    page_number: int | None = None
    speaker: str = ""
    image_ref: str = ""


class SourceSegmentInfo(BaseModel):
    ordinal: int
    kind: str = "text_block"          # page | paragraph | table_row | speaker_turn | text_block
    label: str = ""
    speaker: str = ""
    page_number: int | None = None
    start: int
    end: int
    text: str = ""


class SourceSummary(BaseModel):
    id: str
    kind: str = "text"                # text | pdf | docx | image | transcript | clarification_answer
    label: str = ""
    text: str = ""
    char_count: int = 0
    segments: list[SourceSegmentInfo] = Field(default_factory=list)
    meta: dict[str, object] = Field(default_factory=dict)


class SemanticCheck(BaseModel):
    check_id: str = ""
    claim: str = ""
    evidence_quote: str = ""
    source_id: str = ""
    relation: Literal["entails", "contradicts", "not_entailed", "uncertain"] = "entails"
    confidence: float = 0.0
    optional: bool = False
    explanation: str = ""
    method: Literal["rules", "ai"] = "rules"


class Requirement(BaseModel):
    id: str
    title: str
    description: str
    category: str
    proposed_classification: str
    final_classification: FinalClassification
    source_quote: str = ""
    quote_status: QuoteStatus
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    rationale: str = ""
    classification_reasons: list[str] = Field(default_factory=list)
    is_inferred: bool = False
    ambiguity_terms: list[str] = Field(default_factory=list)
    review_flags: list[str] = Field(default_factory=list)
    # Round 3 additions
    source_id: str = ""
    source_label: str = ""
    stable_key: str = ""
    semantic_checks: list[SemanticCheck] = Field(default_factory=list)
    superseded_by: str = ""


class MissingDecision(BaseModel):
    id: str
    key: str
    title: str
    category: str
    description: str
    why_it_matters: str
    priority: Priority
    suggested_question: str
    related_requirement_ids: list[str] = Field(default_factory=list)
    source: Literal["template", "validation"] = "template"


class Contradiction(BaseModel):
    id: str
    title: str
    description: str
    quote_a: str
    quote_b: str
    evidence_a: EvidenceSpan | None = None
    evidence_b: EvidenceSpan | None = None
    severity: Priority = Priority.HIGH
    related_requirement_ids: list[str] = Field(default_factory=list)
    detected_by: Literal["ai", "rules", "both", "semantic"] = "rules"
    source_a_id: str = ""
    source_a_label: str = ""
    source_b_id: str = ""
    source_b_label: str = ""
    explanation: str = ""


class ClarificationQuestion(BaseModel):
    id: str
    priority: Priority
    kind: Literal["unclear_requirement", "contradiction", "missing_decision", "open_question"]
    question: str
    why_it_matters: str
    related_requirement_ids: list[str] = Field(default_factory=list)
    related_decision_id: str = ""
    source_quotes: list[str] = Field(default_factory=list)


class Deliverable(BaseModel):
    id: str
    title: str
    description: str = ""
    included: bool = True
    source_requirement_ids: list[str] = Field(default_factory=list)
    note: str = ""


class Recommendation(BaseModel):
    id: str
    title: str
    description: str
    category: str
    priority: Priority
    rationale: str
    related_decision_id: str = ""


class Exclusion(BaseModel):
    id: str
    title: str
    description: str = ""
    source_quote: str = ""
    quote_status: QuoteStatus = QuoteStatus.VERIFIED
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class Preference(BaseModel):
    aspect: str
    value: str
    source_quote: str = ""
    quote_status: QuoteStatus = QuoteStatus.VERIFIED
    vague: bool = False                  # True when the preference relies on unresolved vague wording
    vague_terms: list[str] = Field(default_factory=list)


class BudgetInfo(BaseModel):
    mentioned: bool = False
    amount_text: str = ""
    amount_min: float | None = None
    amount_max: float | None = None
    currency: str = ""
    currency_verified: bool = False      # True only when the currency is explicitly stated in the request
    is_flexible: bool = False
    is_flexible_verified: bool = False   # True only when flexibility is explicitly stated in the request
    notes: str = ""
    source_quote: str = ""
    quote_status: QuoteStatus = QuoteStatus.ABSENT
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    review_notes: list[str] = Field(default_factory=list)


class TimelineInfo(BaseModel):
    mentioned: bool = False
    deadline_text: str = ""
    deadline_iso: str = ""
    duration_text: str = ""
    is_fixed: bool = False
    is_fixed_verified: bool = False      # True only when the request says fixed/hard/strict or anchors to an event
    is_event_anchored: bool = False      # e.g. "before Diwali" — a deadline anchored to an event, not a calendar date
    notes: str = ""
    source_quote: str = ""
    quote_status: QuoteStatus = QuoteStatus.ABSENT
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    review_notes: list[str] = Field(default_factory=list)


class Integration(BaseModel):
    id: str
    name: str
    purpose: str = ""
    source_quote: str = ""
    quote_status: QuoteStatus = QuoteStatus.VERIFIED
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class Constraint(BaseModel):
    id: str
    title: str
    description: str = ""
    source_quote: str = ""
    quote_status: QuoteStatus = QuoteStatus.VERIFIED
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class ValidationWarning(BaseModel):
    code: str
    message: str
    severity: Literal["info", "warning", "error"] = "warning"
    related_id: str = ""


class ProjectInfo(BaseModel):
    title: str
    project_type: str
    project_type_label: str
    project_type_reason: str = ""
    objective: str
    objective_verified: bool = False
    summary: str = ""
    template_key: str = ""
    template_name: str = ""


class InputStats(BaseModel):
    characters: int
    words: int
    masked_total: int = 0
    masked_counts: dict[str, int] = Field(default_factory=dict)
    injection_signals: int = 0


class StageReport(BaseModel):
    stage: str
    label: str
    status: Literal["completed", "skipped", "failed"]
    duration_ms: float = 0.0
    detail: str = ""


class ExtractionMeta(BaseModel):
    model: str = ""
    attempts: int = 0
    duration_ms: float = 0.0
    repaired_json: bool = False


class BriefDocument(BaseModel):
    title: str
    markdown: str


class AnalysisResponse(BaseModel):
    request_id: str
    original_request: str
    project: ProjectInfo
    confirmed_requirements: list[Requirement] = Field(default_factory=list)
    unclear_requirements: list[Requirement] = Field(default_factory=list)
    missing_decisions: list[MissingDecision] = Field(default_factory=list)
    contradictions: list[Contradiction] = Field(default_factory=list)
    exclusions: list[Exclusion] = Field(default_factory=list)
    deliverables: list[Deliverable] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    design_preferences: list[Preference] = Field(default_factory=list)
    budget: BudgetInfo = Field(default_factory=BudgetInfo)
    timeline: TimelineInfo = Field(default_factory=TimelineInfo)
    integrations: list[Integration] = Field(default_factory=list)
    constraints: list[Constraint] = Field(default_factory=list)
    brief: BriefDocument
    validation_warnings: list[ValidationWarning] = Field(default_factory=list)
    stages: list[StageReport] = Field(default_factory=list)
    input_stats: InputStats
    extraction_meta: ExtractionMeta = Field(default_factory=ExtractionMeta)
    # Round 3 additions
    sources: list[SourceSummary] = Field(default_factory=list)
    analysis_version: int = 0
    clarification_context: str = ""


class AnalyzeRequest(BaseModel):
    text: str = Field(description="Unstructured client request")


class ErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool = False
    details: dict[str, object] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = "briefready-ai"
    version: str
    ai_configured: bool
    model: str
    max_input_chars: int
    rate_limit_per_minute: int
    persistence_configured: bool = True
    db_ok: bool = True
    semantic_enabled: bool = True
    ocr_enabled: bool = True
