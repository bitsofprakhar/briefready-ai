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
    SourceSegmentInfo,
    SourceSummary,
    StageReport,
    ValidationWarning,
)
from app.schemas.analysis import Priority as QuestionPriority
from app.services import brief_generator, intelligence_engine, question_engine
from app.services.ai_extractor import AIExtractor
from app.services.evidence import restore_extraction_text
from app.services.input_processor import ProcessedInput, ProcessedSource, process_input
from app.services.semantic_engine import apply_semantic_verification
from app.services.validation_engine import validate_extraction, validate_extraction_multi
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


_DECISION_INTENTS_SUPPRESSIBLE = {
    "backend_database", "app_store_accounts", "budget", "timeline", "accounts_login",
    "payments", "content_provision", "pages_structure", "domain_hosting",
    "notifications", "booking", "admin_maintenance", "seo", "design_direction",
}


def _filter_resolved_questions(
    questions: list[ClarificationQuestion],
    missing: list,
    resolved_question_identities: dict | None,
) -> list[ClarificationQuestion]:
    """Keep genuinely resolved questions/decisions out of later analyses.

    A question is suppressed only when it is the same resolved question (same key/text) or a
    decision-linked question whose decision the client already resolved. Distinct questions
    that merely share keywords are preserved.
    """
    if not resolved_question_identities:
        return questions
    from app.services.question_engine import _decision_intent
    from app.utils.text import normalize_ws

    resolved_texts = set(resolved_question_identities.get("texts", set()))
    resolved_decisions = set(resolved_question_identities.get("decisions", set()))
    resolved_intents = set(resolved_question_identities.get("intents", set()))
    missing_by_id = {m.id: m for m in missing}
    kept: list[ClarificationQuestion] = []
    for q in questions:
        qtext = normalize_ws(q.question).lower()
        if qtext in resolved_texts:
            continue
        if q.related_decision_id and q.related_decision_id in missing_by_id:
            md = missing_by_id[q.related_decision_id]
            if md.key in resolved_decisions:
                # Still reported as missing by the new analysis: the earlier resolution was
                # not sufficient evidence for this round -> keep the follow-up (handled in the
                # round status as "resolved" only when genuinely resolved).
                continue
        q_intent = ""
        if q.related_decision_id and q.related_decision_id in missing_by_id:
            md = missing_by_id[q.related_decision_id]
            q_intent = _decision_intent(q.question, md.key, md.title)
        elif q.kind in ("unclear_requirement", "open_question"):
            q_intent = _decision_intent(q.question, "", "")
        if q_intent and q_intent in resolved_intents and q_intent in _DECISION_INTENTS_SUPPRESSIBLE:
            continue
        kept.append(q)
    for i, q in enumerate(kept, 1):
        q.id = f"Q-{i}"
    return kept


# --------------------------------------------------------------------------- multi-source pipeline (Round 3)

def _source_summary(src: ProcessedSource) -> SourceSummary:
    return SourceSummary(
        id=src.source_id,
        kind=src.kind,
        label=src.label,
        text=src.original_text,
        char_count=src.characters,
        segments=[
            SourceSegmentInfo(
                ordinal=seg.ordinal,
                kind=seg.kind,
                label=seg.label,
                speaker=seg.speaker,
                page_number=seg.page_number,
                start=seg.start,
                end=seg.end,
                text=seg.text,
            )
            for seg in src.segments
        ],
        meta={k: v for k, v in (src.meta or {}).items() if isinstance(v, str | int | float | bool | list | dict) or v is None},
    )


async def run_analysis_sources(
    sources: list[ProcessedSource],
    settings: Settings,
    extractor: AIExtractor | None = None,
    on_stage: StageCallback | None = None,
    semantic_verifier=None,
    *,
    request_id: str | None = None,
    analysis_version: int = 0,
    clarification_context: str = "",
    resolved_statements: list[str] | None = None,
    resolved_question_identities: dict | None = None,
) -> AnalysisResponse:
    """Run the full pipeline over one or more already-processed sources.

    Used by the persistent project flow. The legacy `run_analysis(text, ...)` path is
    unchanged; this path adds multi-source provenance, cross-source contradictions and
    semantic verification (which can only downgrade/flag, never confirm).
    """
    stages: list[StageReport] = []
    warnings: list[ValidationWarning] = []

    async def _stage_done(report: StageReport) -> None:
        stages.append(report)
        await _emit(on_stage, report)

    # ---------------------------------------------------------------- 1. Input processing (already processed)
    t0 = time.perf_counter()
    total_chars = sum(s.characters for s in sources)
    total_masked = sum(s.masked_total for s in sources)
    await _stage_done(_report(
        "input_processing", t0,
        detail=f"{len(sources)} source(s) · {total_chars} characters · {total_masked} sensitive item(s) masked before AI",
    ))

    # ---------------------------------------------------------------- 2. AI extraction
    t0 = time.perf_counter()
    extractor = extractor or AIExtractor(settings)
    extraction, meta = await extractor.extract_sources(sources)
    combined_mapping: dict[str, str] = {}
    for s in sources:
        combined_mapping.update(s.mapping)
    extraction = restore_extraction_text(extraction, combined_mapping)
    await _stage_done(_report(
        "ai_extraction", t0,
        detail=f"{len(extraction.requirements)} candidate requirement(s) proposed by {meta.get('model', 'the model')}",
    ))

    # ---------------------------------------------------------------- 3. Validation + semantic verification
    t0 = time.perf_counter()
    validated = validate_extraction_multi(sources, extraction, resolved_statements=resolved_statements)
    warnings.extend(validated.warnings)
    sem_warnings = await apply_semantic_verification(
        validated, settings, semantic_verifier, sources=sources, resolved_statements=resolved_statements
    )
    warnings.extend(sem_warnings)
    semantic_count = sum(len(r.semantic_checks) for r in validated.confirmed + validated.unclear)
    await _stage_done(_report(
        "evidence_validation", t0,
        detail=(
            f"{len(validated.confirmed)} confirmed · {len(validated.unclear)} need clarification · "
            f"{len(validated.contradictions)} contradiction(s) · {len(validated.ambiguities)} ambiguous expression(s)"
            + (f" · {semantic_count} semantic check(s)" if semantic_count else "")
        ),
    ))

    # ---------------------------------------------------------------- 4. Intelligence
    t0 = time.perf_counter()
    combined_text = "\n".join(s.original_text for s in sources)
    gaps = intelligence_engine.analyze_gaps(validated, combined_text)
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
        None, validated, missing, extraction.open_questions
    )
    questions = _filter_resolved_questions(questions, missing, resolved_question_identities)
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
    first_text_source = next((s for s in sources if s.kind == "text"), sources[0] if sources else None)
    original_request = first_text_source.original_text if first_text_source is not None else combined_text
    brief_md = brief_generator.generate_brief(
        project=validated.project,
        original_request=original_request,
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
        sources=sources,
        clarification_context=clarification_context,
    )
    await _stage_done(_report(
        "brief_generation", t0,
        detail=f"{len(deliverables)} deliverable(s) from confirmed scope · {len(brief_md):,} characters",
    ))

    merged_mask_counts: dict[str, int] = {}
    for s in sources:
        for k, v in s.mask_counts.items():
            merged_mask_counts[k] = merged_mask_counts.get(k, 0) + v

    response = AnalysisResponse(
        request_id=request_id or (sources[0].request_id if sources else "") or "project",
        original_request=original_request,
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
            characters=total_chars,
            words=sum(s.words for s in sources),
            masked_total=total_masked,
            masked_counts=merged_mask_counts,
            injection_signals=sum(len(s.injection_signals) for s in sources),
        ),
        extraction_meta=ExtractionMeta(**meta),
        sources=[_source_summary(s) for s in sources],
        analysis_version=analysis_version,
        clarification_context=clarification_context,
    )

    log_event(
        "analysis_complete",
        request_id=response.request_id,
        sources=len(sources),
        confirmed=len(validated.confirmed),
        unclear=len(validated.unclear),
        missing=len(missing),
        questions=len(questions),
        warnings=len(warnings),
    )
    return response
