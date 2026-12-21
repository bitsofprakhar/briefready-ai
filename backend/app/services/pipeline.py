"""Analysis pipeline orchestrator.

Runs the stages in order, each as a separate module, and records REAL stage
completion reports (used by the API and the frontend progress indicator):

  1. input_processing      — validation, normalisation, masking, injection scan
  2. ai_extraction         — Gemini structured extraction (proposes)
  3. evidence_validation   — quote verification, interpretation checks, ambiguity/contradiction detection
  4. requirement_intelligence — template comparison, missing decisions, recommendations
  5. question_generation   — prioritised, deduplicated clarification questions
  6. brief_generation      — structured brief + deliverables from confirmed scope
"""
from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from app.config import Settings
from app.schemas.analysis import (
    AnalysisResponse,
    BriefDocument,
    ClarificationQuestion,
    Deliverable,
    ExtractionMeta,
    InputStats,
    MissingDecision,
    Recommendation,
    StageReport,
    ValidationWarning,
)
from app.schemas.analysis import Priority as QuestionPriority
from app.services import brief_generator, intelligence_engine, question_engine
from app.services.ai_extractor import AIExtractor
from app.services.evidence import restore_extraction_text
from app.services.input_processor import ProcessedInput, process_input
from app.services.validation_engine import validate_extraction
from app.utils.logging import log_event

StageCallback = Callable[[StageReport], Awaitable[None] | None]

STAGE_LABELS = {
    "input_processing": "Understanding the request",
    "ai_extraction": "Extracting requirements",
    "evidence_validation": "Checking evidence and meaning",
    "requirement_intelligence": "Detecting gaps and decisions",
    "question_generation": "Preparing clarification questions",
    "brief_generation": "Preparing the brief",
}


def _report(stage: str, started: float, status: str = "completed", detail: str = "") -> StageReport:
    return StageReport(
        stage=stage,
        label=STAGE_LABELS.get(stage, stage),
        status=status,  # type: ignore[arg-type]
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
        detail=detail,
    )


async def _emit(callback: StageCallback | None, report: StageReport) -> None:
    if callback is None:
        return
    result = callback(report)
    if hasattr(result, "__await__"):
        await result  # type: ignore[misc]


async def run_analysis(
    text: str,
    settings: Settings,
    extractor: AIExtractor | None = None,
    on_stage: StageCallback | None = None,
) -> AnalysisResponse:
    """Execute the full analysis pipeline for one request."""
    stages: list[StageReport] = []
    warnings: list[ValidationWarning] = []

    async def _stage_done(report: StageReport) -> None:
        stages.append(report)
        await _emit(on_stage, report)

    # ---------------------------------------------------------------- 1. Input processing
    t0 = time.perf_counter()
    processed: ProcessedInput = process_input(text, settings)
    await _stage_done(_report(
        "input_processing", t0,
        detail=f"{processed.characters} characters · {processed.masked_total} sensitive item(s) masked before AI",
    ))

    # ---------------------------------------------------------------- 2. AI extraction
    t0 = time.perf_counter()
    extractor = extractor or AIExtractor(settings)
    extraction, meta = await extractor.extract(processed)
    # The model only saw masked text; restore original values it echoed as placeholders.
    extraction = restore_extraction_text(extraction, processed.mapping)
    await _stage_done(_report(
        "ai_extraction", t0,
        detail=f"{len(extraction.requirements)} candidate requirement(s) proposed by {meta.get('model', 'the model')}",
    ))

    # ---------------------------------------------------------------- 3. Validation
    t0 = time.perf_counter()
    validated = validate_extraction(processed, extraction)
    warnings.extend(validated.warnings)
    await _stage_done(_report(
        "evidence_validation", t0,
        detail=(
            f"{len(validated.confirmed)} confirmed · {len(validated.unclear)} need clarification · "
            f"{len(validated.contradictions)} contradiction(s) · {len(validated.ambiguities)} ambiguous expression(s)"
        ),
    ))

    # ---------------------------------------------------------------- 4. Intelligence
    t0 = time.perf_counter()
    gaps = intelligence_engine.analyze_gaps(validated, processed.original_text)
    missing: list[MissingDecision] = gaps["missing_decisions"]
    recommendations: list[Recommendation] = gaps["recommendations"]
    validated.project.template_key = gaps["template_key"]
    validated.project.template_name = gaps["template_name"]
    validated.project.project_type = gaps["template_key"]
    validated.project.project_type_label = gaps["template_name"]
    validated.project.project_type_reason = gaps["project_type_reason"]
    await _stage_done(_report(
        "requirement_intelligence", t0,
        detail=f"{gaps['template_name']} template · {len(missing)} missing decision(s) · {len(recommendations)} optional recommendation(s)",
    ))

    # ---------------------------------------------------------------- 5. Questions
    t0 = time.perf_counter()
    questions: list[ClarificationQuestion] = question_engine.generate_questions(
        processed, validated, missing, extraction.open_questions
    )
    # Link validation-sourced missing decisions to their question ids
    for q in questions:
        if q.related_decision_id:
            md = next((m for m in missing if m.id == q.related_decision_id), None)
            if md is not None:
                md.suggested_question = q.question
                if md.priority != q.priority and q.priority == QuestionPriority.BLOCKER:
                    md.priority = q.priority
    blockers = sum(1 for q in questions if q.priority.value == "blocker")
    await _stage_done(_report(
        "question_generation", t0,
        detail=f"{len(questions)} question(s) ranked · {blockers} blocker(s)",
    ))

    # ---------------------------------------------------------------- 6. Brief
    t0 = time.perf_counter()
    deliverables: list[Deliverable] = brief_generator.build_deliverables(
        validated.deliverables, validated.confirmed, validated.exclusions
    )
    if not deliverables:
        warnings.append(ValidationWarning(
            code="no_confirmed_deliverables",
            message="No deliverables could be confirmed from the request as written. Resolve the open questions before agreeing scope.",
            severity="info",
        ))
    brief_md = brief_generator.generate_brief(
        project=validated.project,
        original_request=processed.original_text,
        confirmed=validated.confirmed,
        unclear=validated.unclear,
        missing=missing,
        contradictions=validated.contradictions,
        exclusions=validated.exclusions,
        deliverables=deliverables,
        recommendations=recommendations,
        questions=questions,
        preferences=validated.preferences,
        budget=validated.budget,
        timeline=validated.timeline,
        integrations=validated.integrations,
        constraints=validated.constraints,
    )
    await _stage_done(_report(
        "brief_generation", t0,
        detail=f"{len(deliverables)} deliverable(s) from confirmed scope · {len(brief_md):,} characters",
    ))

    # ---------------------------------------------------------------- Assemble response
    response = AnalysisResponse(
        request_id=processed.request_id,
        original_request=processed.original_text,
        project=validated.project,
        confirmed_requirements=validated.confirmed,
        unclear_requirements=validated.unclear,
        missing_decisions=missing,
        contradictions=validated.contradictions,
        exclusions=validated.exclusions,
        deliverables=deliverables,
        recommendations=recommendations,
        questions=questions,
        design_preferences=validated.preferences,
        budget=validated.budget,
        timeline=validated.timeline,
        integrations=validated.integrations,
        constraints=validated.constraints,
        brief=BriefDocument(title=validated.project.title, markdown=brief_md),
        validation_warnings=warnings,
        stages=stages,
        input_stats=InputStats(
            characters=processed.characters,
            words=processed.words,
            masked_total=processed.masked_total,
            masked_counts=processed.mask_counts,
            injection_signals=len(processed.injection_signals),
        ),
        extraction_meta=ExtractionMeta(**meta),
    )

    log_event(
        "analysis_complete",
        request_id=processed.request_id,
        confirmed=len(validated.confirmed),
        unclear=len(validated.unclear),
        missing=len(missing),
        questions=len(questions),
        warnings=len(warnings),
    )
    return response
