"""Persistent project workflows: ownership, sources, analyses, rounds, answers, briefs, events.

All correctness-critical state is stored in the database and committed before events are
emitted. Raw uploaded file bytes are never stored — only extracted text, provenance and checksums.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    Analysis,
    AnalysisSource,
    AnswerSubmission,
    BriefVersion,
    ClarificationRound,
    ClientAnswer,
    Event,
    Project,
    Question,
    Requirement,
    RoundQuestion,
    ShareToken,
    Source,
    SourceSegment,
    utcnow,
)
from app.schemas.analysis import AnalysisResponse
from app.services.input_processor import ProcessedSource, process_source
from app.services.input_processor import SourceSegment as ProcSegment
from app.utils.errors import (
    AnswerLockedError,
    AnswerRequiredError,
    IdempotencyConflictError,
    InputValidationError,
    LinkExpiredError,
    LinkInvalidError,
    LinkRevokedError,
    ProjectNotFoundError,
    QuestionNotInRoundError,
    RoundClosedError,
    VersionConflictError,
)
from app.utils.text import content_tokens, normalize_ws

# --------------------------------------------------------------------------- tokens & hashing

def generate_secret_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def payload_hash(payload: object) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def iso(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return _aware(dt).isoformat()


def token_validity_days(token: ShareToken) -> int:
    """Whole days the link was issued for (used to display expiry without client-clock overshoot)."""
    seconds = (_aware(token.expires_at) - _aware(token.created_at)).total_seconds()
    return max(1, int(round(seconds / 86400)))


# --------------------------------------------------------------------------- ownership

def get_owned_project(db: Session, project_id: str, owner_key: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise ProjectNotFoundError("Project not found.")
    if not secrets.compare_digest(project.owner_key_hash, hash_token(owner_key)):
        raise ProjectNotFoundError("Project not found.")
    return project


def list_owned_projects(db: Session, owner_key: str) -> list[Project]:
    return list(db.scalars(
        select(Project).where(Project.owner_key_hash == hash_token(owner_key), Project.deleted_at.is_(None)).order_by(Project.updated_at.desc())
    ))


def rotate_owner_key(db: Session, project: Project) -> str:
    """Replace the owner's recovery code for every project that shares the current key.

    A browser's owner key is shared by all projects created from that browser. Rotating only
    one project would silently lock those other projects out of the browser's new key, so the
    old key stops working everywhere it was used and the new key inherits all of them.
    """
    new_key = generate_secret_token()
    old_hash = project.owner_key_hash
    new_hash = hash_token(new_key)
    now = utcnow()
    for owned in db.scalars(select(Project).where(Project.owner_key_hash == old_hash)):
        owned.owner_key_hash = new_hash
        owned.version += 1
        owned.updated_at = now
    db.flush()
    return new_key


# --------------------------------------------------------------------------- events

def append_event(db: Session, project_id: str, event_type: str, payload: dict | None = None, round_id: str | None = None) -> Event:
    event = Event(project_id=project_id, round_id=round_id, type=event_type, payload=payload or {})
    db.add(event)
    db.flush()
    return event


def serialize_event(event: Event) -> dict:
    return {
        "id": event.id,
        "type": event.type,
        "project_id": event.project_id,
        "round_id": event.round_id,
        "payload": event.payload or {},
        "created_at": iso(event.created_at),
    }


# --------------------------------------------------------------------------- sources

def create_source(
    db: Session,
    project_id: str,
    *,
    kind: str,
    label: str,
    text: str,
    segments: list[ProcSegment] | None = None,
    meta: dict | None = None,
) -> Source:
    checksum = hashlib.sha256(text.encode()).hexdigest()
    src = Source(
        project_id=project_id,
        kind=kind,
        label=label[:255],
        content_text=text,
        char_count=len(text),
        checksum=checksum,
        meta=meta or {},
        status="active",
    )
    db.add(src)
    db.flush()
    for seg in segments or []:
        db.add(SourceSegment(
            source_id=src.id,
            ordinal=seg.ordinal,
            kind=seg.kind,
            label=seg.label[:255],
            speaker=seg.speaker[:120],
            page_number=seg.page_number,
            start_offset=seg.start,
            end_offset=seg.end,
            text=seg.text,
            meta=seg.meta or {},
        ))
    db.flush()
    return src


def source_segments(db: Session, src: Source) -> list[ProcSegment]:
    rows = list(db.scalars(select(SourceSegment).where(SourceSegment.source_id == src.id).order_by(SourceSegment.ordinal)))
    if not rows:
        from app.services.input_processor import segment_plain_text

        return segment_plain_text(src.content_text)
    return [
        ProcSegment(
            ordinal=s.ordinal, kind=s.kind, label=s.label, speaker=s.speaker, page_number=s.page_number,
            start=s.start_offset, end=s.end_offset, text=s.text, meta=s.meta or {},
        )
        for s in rows
    ]


def active_sources(db: Session, project_id: str) -> list[Source]:
    """Active sources: original text request first, then uploads, then current client answers."""
    rows = list(db.scalars(
        select(Source).where(Source.project_id == project_id, Source.status == "active").order_by(Source.created_at, Source.id)
    ))
    rank = {"text": 0, "pdf": 1, "docx": 1, "transcript": 1, "image": 1, "clarification_answer": 2}
    return sorted(rows, key=lambda s: rank.get(s.kind, 1))


def build_processed_sources(db: Session, project_id: str, settings: Settings) -> list[ProcessedSource]:
    sources = active_sources(db, project_id)
    out: list[ProcessedSource] = []
    for i, src in enumerate(sources, 1):
        meta = dict(src.meta or {})
        if src.kind == "clarification_answer":
            rq = db.get(RoundQuestion, meta.get("round_question_id", "")) if meta.get("round_question_id") else None
            if rq is not None and rq.status in ("resolved", "needs_further_clarification", "under_review"):
                meta["historical_resolution_summary"] = rq.resolution_summary or ""
                meta["historical_resolution_status"] = rq.status
        out.append(process_source(
            src.id, src.kind, src.label, src.content_text, settings,
            segments=source_segments(db, src), meta=meta, min_chars=1,
            mask_prefix=f"S{i}_",
        ))
    return out


def serialize_source(src: Source) -> dict:
    return {
        "id": src.id,
        "kind": src.kind,
        "label": src.label,
        "char_count": src.char_count,
        "status": src.status,
        "meta": {k: v for k, v in (src.meta or {}).items() if k != "checksum"},
        "created_at": iso(src.created_at),
        "removed_at": iso(src.removed_at) if src.removed_at else None,
    }


# --------------------------------------------------------------------------- analyses & persistence

def next_analysis_version(db: Session, project_id: str) -> int:
    current = db.scalar(select(func.max(Analysis.version_number)).where(Analysis.project_id == project_id))
    return int(current or 0) + 1


def create_analysis(db: Session, project: Project, trigger: str) -> Analysis:
    sources = active_sources(db, project.id)
    manifest = [
        {"source_id": s.id, "checksum": s.checksum, "kind": s.kind, "label": s.label}
        for s in sources
    ]
    analysis = Analysis(
        project_id=project.id,
        version_number=next_analysis_version(db, project.id),
        trigger=trigger,
        status="queued",
        source_manifest=manifest,
    )
    db.add(analysis)
    db.flush()
    for s in sources:
        db.add(AnalysisSource(
            analysis_id=analysis.id, source_id=s.id, source_checksum=s.checksum,
            source_label=s.label, source_kind=s.kind,
        ))
    append_event(db, project.id, "analysis_started", {"analysis_id": analysis.id, "version": analysis.version_number, "trigger": trigger})
    project.version += 1
    project.updated_at = utcnow()
    db.flush()
    return analysis


def persist_analysis_result(db: Session, project: Project, analysis: Analysis, result: AnalysisResponse) -> tuple[list[Question], BriefVersion | None]:
    """Persist requirements, evidence, questions and a new brief version for a completed analysis."""
    sources = active_sources(db, project.id)
    default_source_id = sources[0].id if sources else ""

    # Requirements + evidence references
    all_reqs = list(result.confirmed_requirements) + list(result.unclear_requirements)
    for r in all_reqs:
        db.add(Requirement(
            project_id=project.id,
            analysis_id=analysis.id,
            stable_key=r.stable_key or f"req-{r.id}",
            origin_requirement_id=None,
            title=r.title,
            description=r.description,
            category=r.category,
            proposed_classification=r.proposed_classification,
            final_classification=r.final_classification.value,
            source_quote=r.source_quote,
            quote_status=r.quote_status.value,
            is_inferred=r.is_inferred,
            constraints=list(r.constraints),
            ambiguity_terms=list(r.ambiguity_terms),
            review_flags=list(r.review_flags),
            classification_reasons=list(r.classification_reasons),
            rationale=r.rationale,
            semantic=[c.model_dump(mode="json") for c in r.semantic_checks],
            superseded_by_requirement_id=r.superseded_by or None,
            source_id=r.source_id,
            source_label=r.source_label,
        ))
        for ev in r.evidence:
            db.add(_evidence_row(project.id, analysis.id, "requirement", r.id, ev, default_source_id))

    for c in result.contradictions:
        if c.evidence_a is not None:
            db.add(_evidence_row(project.id, analysis.id, "contradiction_a", c.id, c.evidence_a, default_source_id))
        if c.evidence_b is not None:
            db.add(_evidence_row(project.id, analysis.id, "contradiction_b", c.id, c.evidence_b, default_source_id))
    for e in result.exclusions:
        for ev in e.evidence:
            db.add(_evidence_row(project.id, analysis.id, "exclusion", e.id, ev, default_source_id))
    for i in result.integrations:
        for ev in i.evidence:
            db.add(_evidence_row(project.id, analysis.id, "integration", i.id, ev, default_source_id))
    for c in result.constraints:
        for ev in c.evidence:
            db.add(_evidence_row(project.id, analysis.id, "constraint", c.id, ev, default_source_id))
    for ev in result.budget.evidence:
        db.add(_evidence_row(project.id, analysis.id, "budget", "budget", ev, default_source_id))
    for ev in result.timeline.evidence:
        db.add(_evidence_row(project.id, analysis.id, "timeline", "timeline", ev, default_source_id))

    # Questions
    decision_key_by_id = {m.id: m.key for m in result.missing_decisions}
    question_rows: list[Question] = []
    for q in result.questions:
        decision_key = decision_key_by_id.get(q.related_decision_id, "") if q.related_decision_id else ""
        # Identity of a question across analyses is its kind + normalized text, so round status
        # and resolution follow the logical question even though each analysis stores new rows.
        qkey = hashlib.sha1(f"{q.kind}|{normalize_ws(q.question).lower()}".encode()).hexdigest()[:20]
        row = Question(
            project_id=project.id,
            analysis_id=analysis.id,
            question_key=qkey,
            priority=q.priority.value,
            kind=q.kind,
            question=q.question,
            why_it_matters=q.why_it_matters,
            related_requirement_ids=list(q.related_requirement_ids),
            related_decision_key=decision_key,
            source_quotes=list(q.source_quotes),
        )
        db.add(row)
        question_rows.append(row)
    db.flush()

    # Brief version (protect manual edits)
    previous_current = db.scalar(select(BriefVersion).where(BriefVersion.project_id == project.id, BriefVersion.status == "current"))
    brief = create_generated_brief(
        db, project, analysis.id, result.brief.title, result.brief.markdown,
        source="regenerated" if previous_current is not None else "generated",
        parent=previous_current,
    )

    analysis.result = result.model_dump(mode="json")
    analysis.extraction_meta = result.extraction_meta.model_dump(mode="json")
    analysis.warnings = [w.model_dump(mode="json") for w in result.validation_warnings]
    analysis.status = "completed"
    analysis.completed_at = utcnow()
    project.current_analysis_id = analysis.id
    project.title = result.project.title[:200]
    project.project_type = result.project.project_type
    project.updated_at = utcnow()
    db.flush()
    return question_rows, brief


def _evidence_row(project_id: str, analysis_id: str, owner_type: str, owner_ref: str, ev, default_source_id: str):
    source_id = ev.source_id or default_source_id
    return EvidenceReferenceFactory(
        project_id=project_id, analysis_id=analysis_id, owner_type=owner_type, owner_ref=owner_ref,
        source_id=source_id, start_offset=ev.start, end_offset=ev.end, quote_text=ev.text,
        location_label=ev.location_label, page_number=ev.page_number, speaker=ev.speaker,
        image_region=None,
    )


def EvidenceReferenceFactory(**kwargs):  # local alias to keep the import list tidy
    from app.models import EvidenceReference

    return EvidenceReference(**kwargs)


def mark_analysis_failed(db: Session, analysis: Analysis, code: str, message: str) -> None:
    analysis.status = "failed"
    analysis.error_code = code
    analysis.error_message = message[:500]
    analysis.completed_at = utcnow()
    db.flush()


# --------------------------------------------------------------------------- brief versions

def create_generated_brief(
    db: Session,
    project: Project,
    analysis_id: str | None,
    title: str,
    markdown: str,
    *,
    source: str = "generated",
    parent: BriefVersion | None = None,
) -> BriefVersion:
    max_version = db.scalar(select(func.max(BriefVersion.version_number)).where(BriefVersion.project_id == project.id)) or 0
    current = db.scalar(select(BriefVersion).where(BriefVersion.project_id == project.id, BriefVersion.status == "current"))
    pending = current is not None and current.source == "manual_edit" and source == "regenerated"
    if source == "regenerated":
        for old_pending in db.scalars(select(BriefVersion).where(BriefVersion.project_id == project.id, BriefVersion.status == "pending_review")):
            old_pending.status = "superseded"
    version = BriefVersion(
        project_id=project.id,
        analysis_id=analysis_id,
        version_number=int(max_version) + 1,
        title=title[:255],
        markdown=markdown,
        source=source,
        status="pending_review" if pending else "current",
        parent_version_id=parent.id if parent is not None else (current.id if current is not None else None),
        content_hash=hashlib.sha256(f"{title}\n{markdown}".encode()).hexdigest(),
    )
    if not pending and current is not None:
        current.status = "superseded"
    db.add(version)
    db.flush()
    if not pending:
        project.current_brief_version_id = version.id
    elif project.current_brief_version_id is None:
        project.current_brief_version_id = current.id if current is not None else version.id
    project.updated_at = utcnow()
    append_event(db, project.id, "brief_version_created", {
        "brief_version_id": version.id, "version": version.version_number,
        "source": version.source, "status": version.status,
    })
    return version


def save_manual_brief(db: Session, project: Project, base_version_id: str, title: str, markdown: str) -> BriefVersion:
    current = db.scalar(select(BriefVersion).where(BriefVersion.project_id == project.id, BriefVersion.status == "current"))
    if current is None:
        raise VersionConflictError("The brief has not been generated yet.")
    if base_version_id != current.id:
        raise VersionConflictError(
            "The brief was updated since you started editing. Reload the latest version and merge your changes.",
            details={"current_version_id": current.id, "current_version_number": current.version_number},
        )
    max_version = db.scalar(select(func.max(BriefVersion.version_number)).where(BriefVersion.project_id == project.id)) or 0
    version = BriefVersion(
        project_id=project.id,
        analysis_id=current.analysis_id,
        version_number=int(max_version) + 1,
        title=title[:255],
        markdown=markdown,
        source="manual_edit",
        status="current",
        parent_version_id=current.id,
        base_version_id=current.id,
        content_hash=hashlib.sha256(f"{title}\n{markdown}".encode()).hexdigest(),
    )
    current.status = "superseded"
    db.add(version)
    db.flush()
    project.current_brief_version_id = version.id
    project.updated_at = utcnow()
    append_event(db, project.id, "brief_version_created", {
        "brief_version_id": version.id, "version": version.version_number,
        "source": version.source, "status": version.status,
    })
    return version


def apply_brief_version(db: Session, project: Project, version_id: str) -> BriefVersion:
    version = db.get(BriefVersion, version_id)
    if version is None or version.project_id != project.id:
        raise ProjectNotFoundError("Brief version not found.")
    if version.status == "current":
        return version
    current = db.scalar(select(BriefVersion).where(BriefVersion.project_id == project.id, BriefVersion.status == "current"))
    if current is not None and current.id != version.id:
        current.status = "superseded"
    version.status = "current"
    project.current_brief_version_id = version.id
    project.updated_at = utcnow()
    append_event(db, project.id, "brief_version_created", {
        "brief_version_id": version.id, "version": version.version_number,
        "source": version.source, "status": version.status,
    })
    db.flush()
    return version


def serialize_brief_version(v: BriefVersion, include_markdown: bool = False) -> dict:
    data = {
        "id": v.id,
        "version_number": v.version_number,
        "title": v.title,
        "source": v.source,
        "status": v.status,
        "parent_version_id": v.parent_version_id,
        "base_version_id": v.base_version_id,
        "content_hash": v.content_hash,
        "created_at": iso(v.created_at),
        "analysis_id": v.analysis_id,
    }
    if include_markdown:
        data["markdown"] = v.markdown
    return data


# --------------------------------------------------------------------------- rounds, tokens, answers

def create_round(
    db: Session,
    project: Project,
    settings: Settings,
    question_ids: list[str],
    *,
    expires_in_days: int | None = None,
    context_message: str = "",
) -> tuple[ClarificationRound, ShareToken, str]:
    if not question_ids:
        raise InputValidationError("Select at least one question to share with the client.")
    analysis_id = project.current_analysis_id
    if not analysis_id:
        raise InputValidationError("Analyse the project before sharing clarification questions.")
    questions = list(db.scalars(select(Question).where(Question.project_id == project.id, Question.analysis_id == analysis_id)))
    by_id = {q.id: q for q in questions}
    selected: list[Question] = []
    for qid in dict.fromkeys(question_ids):
        q = by_id.get(qid)
        if q is None:
            raise QuestionNotInRoundError("One or more selected questions do not belong to the current analysis.")
        selected.append(q)
    max_round = db.scalar(select(func.max(ClarificationRound.round_number)).where(ClarificationRound.project_id == project.id)) or 0
    now = utcnow()
    round_obj = ClarificationRound(
        project_id=project.id,
        round_number=int(max_round) + 1,
        status="open",
        context_message=context_message.strip()[:2000],
        analysis_before_id=analysis_id,
        created_at=now,
        opened_at=now,
    )
    db.add(round_obj)
    db.flush()
    for q in selected:
        snapshot = {
            "id": q.id,
            "question_key": q.question_key,
            "priority": q.priority,
            "kind": q.kind,
            "question": q.question,
            "why_it_matters": q.why_it_matters,
            "related_requirement_ids": list(q.related_requirement_ids or []),
            "related_decision_key": q.related_decision_key,
            "source_quotes": list(q.source_quotes or []),
        }
        db.add(RoundQuestion(
            round_id=round_obj.id, question_id=q.id, question_snapshot=snapshot, status="shared",
        ))
    days = expires_in_days if expires_in_days is not None else settings.share_token_default_expiry_days
    days = max(1, min(int(days), settings.share_token_max_expiry_days))
    raw_token = generate_secret_token()
    token = ShareToken(
        project_id=project.id,
        round_id=round_obj.id,
        token_hash=hash_token(raw_token),
        expires_at=now + timedelta(days=days),
        created_at=now,
    )
    db.add(token)
    project.version += 1
    project.updated_at = now
    append_event(db, project.id, "round_updated", {
        "round_id": round_obj.id, "round_number": round_obj.round_number,
        "status": round_obj.status, "question_count": len(selected),
    }, round_id=round_obj.id)
    db.flush()
    return round_obj, token, raw_token


def validate_share_token(db: Session, raw_token: str) -> tuple[ShareToken, ClarificationRound, Project]:
    token = db.scalar(select(ShareToken).where(ShareToken.token_hash == hash_token(raw_token)))
    if token is None:
        raise LinkInvalidError("This clarification link is not valid.")
    if token.revoked_at is not None:
        raise LinkRevokedError("This clarification link has been revoked by the freelancer.")
    now = utcnow()
    expires = token.expires_at if token.expires_at.tzinfo else token.expires_at.replace(tzinfo=UTC)
    if expires <= now:
        raise LinkExpiredError("This clarification link has expired. Ask the freelancer for a new link.")
    round_obj = db.get(ClarificationRound, token.round_id)
    project = db.get(Project, token.project_id)
    if round_obj is None or project is None or project.deleted_at is not None:
        raise LinkInvalidError("This clarification link is not valid.")
    if round_obj.status != "open":
        raise RoundClosedError("This clarification round is closed. Ask the freelancer for a new link.")
    return token, round_obj, project


def serialize_share_token(token: ShareToken) -> dict:
    now = utcnow()
    expires = _aware(token.expires_at)
    active = token.revoked_at is None and expires > now
    return {
        "id": token.id,
        "round_id": token.round_id,
        "created_at": iso(token.created_at),
        "expires_at": iso(token.expires_at),
        "validity_days": token_validity_days(token),
        "revoked_at": iso(token.revoked_at) if token.revoked_at else None,
        "revoked_reason": token.revoked_reason or "",
        "active": active,
        "use_count": token.use_count,
        "last_accessed_at": iso(token.last_accessed_at) if token.last_accessed_at else None,
    }


def current_answer_for(db: Session, round_question_id: str) -> ClientAnswer | None:
    return db.scalar(select(ClientAnswer).where(
        ClientAnswer.round_question_id == round_question_id, ClientAnswer.is_current.is_(True)
    ).order_by(ClientAnswer.revision_number.desc()))


def serialize_round_question(rq: RoundQuestion, answer: ClientAnswer | None = None) -> dict:
    snap = rq.question_snapshot or {}
    answered = answer is not None
    return {
        "id": rq.id,
        "round_id": rq.round_id,
        "question_id": rq.question_id,
        "status": rq.status,
        "priority": snap.get("priority", "medium"),
        "kind": snap.get("kind", "open_question"),
        "question": snap.get("question", ""),
        "why_it_matters": snap.get("why_it_matters", ""),
        "related_requirement_ids": snap.get("related_requirement_ids", []),
        "related_decision_key": snap.get("related_decision_key", ""),
        "source_quotes": snap.get("source_quotes", []),
        "resolution_summary": rq.resolution_summary or "",
        "resolved_at": iso(rq.resolved_at) if rq.resolved_at else None,
        "updated_at": iso(rq.updated_at),
        "answer_text": answer.answer_text if answer is not None else "",
        "answered_at": iso(answer.created_at) if answer is not None else None,
        # Once an answer is submitted it is locked for this round (immutable project history).
        "locked": answered,
        "answer_revision": answer.revision_number if answer is not None else 0,
    }


def serialize_round(db: Session, round_obj: ClarificationRound, include_token: ShareToken | None = None) -> dict:
    rqs = list(db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == round_obj.id).order_by(RoundQuestion.created_at)))
    tokens = list(db.scalars(select(ShareToken).where(ShareToken.round_id == round_obj.id).order_by(ShareToken.created_at.desc())))
    questions = []
    for rq in rqs:
        ans = current_answer_for(db, rq.id)
        questions.append(serialize_round_question(rq, ans))
    answered_count = sum(1 for q in questions if q["answer_text"])
    resolved_count = sum(1 for q in questions if q["status"] == "resolved")
    data = {
        "id": round_obj.id,
        "round_number": round_obj.round_number,
        "status": round_obj.status,
        "context_message": round_obj.context_message or "",
        "analysis_before_id": round_obj.analysis_before_id,
        "analysis_after_id": round_obj.analysis_after_id,
        "created_at": iso(round_obj.created_at),
        "opened_at": iso(round_obj.opened_at),
        "closed_at": iso(round_obj.closed_at) if round_obj.closed_at else None,
        "questions": questions,
        "share_tokens": [serialize_share_token(t) for t in tokens],
        "progress": {
            "answered": answered_count,
            "resolved": resolved_count,
            "needs_further_clarification": sum(1 for q in questions if q["status"] == "needs_further_clarification"),
            "total": len(questions),
        },
        "server_time": iso(utcnow()),
    }
    if include_token is not None:
        data["share_token"] = serialize_share_token(include_token)
    return data


def client_round_view(db: Session, token: ShareToken, round_obj: ClarificationRound, project: Project) -> dict:
    """Public client view: ONLY the shared questions, their submitted answers and shared context."""
    rqs = list(db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == round_obj.id).order_by(RoundQuestion.created_at)))
    questions: list[dict] = []
    answered = 0
    for rq in rqs:
        snap = rq.question_snapshot or {}
        ans = current_answer_for(db, rq.id)
        if ans is not None:
            answered += 1
        submitted = ans is not None
        questions.append({
            "question_id": rq.question_id,
            "status": rq.status,
            "priority": snap.get("priority", "medium"),
            "kind": snap.get("kind", "open_question"),
            "question": snap.get("question", ""),
            "why_it_matters": snap.get("why_it_matters", ""),
            "context_quotes": snap.get("source_quotes", [])[:2],
            "answer_text": ans.answer_text if ans is not None else "",
            # Submitted answers are immutable for this round; only unanswered questions stay editable.
            "locked": submitted,
            "answered_at": iso(ans.created_at) if ans is not None else None,
            "resolved": rq.status == "resolved",
            "needs_follow_up": rq.status == "needs_further_clarification",
            "under_review": rq.status in ("answered", "under_review"),
            "resolution_summary": rq.resolution_summary or "" if rq.status in ("resolved", "needs_further_clarification") else "",
        })
    priority_order = {"blocker": 0, "high": 1, "medium": 2}
    questions.sort(key=lambda q: priority_order.get(q["priority"], 3))
    resolved = sum(1 for q in questions if q["resolved"])
    needs_follow_up = sum(1 for q in questions if q["needs_follow_up"])
    under_review = sum(1 for q in questions if q["under_review"])
    return {
        "project_title": project.title,
        "round_number": round_obj.round_number,
        "status": round_obj.status,
        "context_message": round_obj.context_message or "",
        "expires_at": iso(token.expires_at),
        "validity_days": token_validity_days(token),
        "server_time": iso(utcnow()),
        "questions": questions,
        "progress": {"answered": answered, "total": len(questions)},
        "resolution": {
            "resolved": resolved,
            "needs_follow_up": needs_follow_up,
            "under_review": under_review,
            "remaining": max(0, len(questions) - resolved - under_review - needs_follow_up),
        },
    }


def submit_answers(
    db: Session,
    project: Project,
    round_obj: ClarificationRound,
    answers: list[dict],
    idempotency_key: str | None,
    settings: Settings,
) -> tuple[dict, Analysis | None, bool]:
    """Persist partial/full client answers and queue revalidation. Returns (response, analysis, created)."""
    key = (idempotency_key or "").strip()[:128] or generate_secret_token()
    cleaned: list[tuple[str, str]] = []
    for item in answers:
        qid = str(item.get("question_id", "")).strip()
        text = str(item.get("answer_text", "")).strip()
        if not qid or not text:
            continue
        if len(text) > settings.max_answer_chars:
            raise InputValidationError(
                f"An answer exceeds the {settings.max_answer_chars:,} character limit.",
                details={"max_chars": settings.max_answer_chars, "question_id": qid},
            )
        cleaned.append((qid, text))
    if not cleaned:
        raise AnswerRequiredError("Enter an answer for at least one question before submitting.")
    # Deduplicate by question id (last wins).
    dedup: dict[str, str] = {}
    for qid, text in cleaned:
        dedup[qid] = text
    payload = {"answers": [{"question_id": q, "answer_text": t} for q, t in sorted(dedup.items())]}
    phash = payload_hash(payload)

    existing = db.scalar(select(AnswerSubmission).where(
        AnswerSubmission.round_id == round_obj.id, AnswerSubmission.idempotency_key == key
    ))
    if existing is not None:
        if existing.payload_hash != phash:
            raise IdempotencyConflictError("This submission key was already used with different answers.")
        return dict(existing.response_snapshot or {}), None, False

    rqs = list(db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == round_obj.id)))
    rq_by_qid = {rq.question_id: rq for rq in rqs}
    for qid in dedup:
        if qid not in rq_by_qid:
            raise QuestionNotInRoundError("One or more questions are not part of this clarification round.")

    # Submitted answers are immutable for this clarification round: reject any attempt to modify
    # or re-submit an already answered question (a retry must reuse the original idempotency key
    # and is handled above; correcting an answer requires a new clarification round).
    locked_qids = [qid for qid in dedup if current_answer_for(db, rq_by_qid[qid].id) is not None]
    if locked_qids:
        locked_questions = [rq_by_qid[qid].question_id for qid in locked_qids]
        raise AnswerLockedError(
            "One or more answers have already been submitted and are locked. "
            "If an answer needs correcting, ask the freelancer for another clarification round.",
            details={"question_ids": locked_questions},
        )

    submission = AnswerSubmission(round_id=round_obj.id, idempotency_key=key, payload_hash=phash)
    db.add(submission)
    db.flush()
    now = utcnow()
    accepted: list[str] = []
    for qid, text in dedup.items():
        rq = rq_by_qid[qid]
        snap = rq.question_snapshot or {}
        prev = current_answer_for(db, rq.id)
        if prev is not None:  # pragma: no cover - guarded above; kept for internal callers
            raise AnswerLockedError(
                "This answer has already been submitted and is locked for this clarification round.",
                details={"question_ids": [qid]},
            )
        revision = 1
        short_q = (snap.get("question", "") or "").strip()
        # Readable source label without a truncated question heading; the full question and
        # round are kept in meta and rendered by the brief generator.
        label = f"Client clarification — Round {round_obj.round_number}"
        src = create_source(
            db, project.id, kind="clarification_answer", label=label, text=text,
            segments=[ProcSegment(ordinal=1, kind="text_block", label=label, start=0, end=len(text), text=text)],
            meta={
                "round_id": round_obj.id,
                "round_question_id": rq.id,
                "question_id": qid,
                "round_number": round_obj.round_number,
                "question": short_q,
            },
        )
        db.add(ClientAnswer(
            project_id=project.id,
            round_id=round_obj.id,
            round_question_id=rq.id,
            revision_number=revision,
            answer_text=text,
            source_id=src.id,
            submission_id=submission.id,
            is_current=True,
            created_at=now,
        ))
        rq.status = "answered"
        rq.resolution_summary = ""
        rq.resolved_at = None
        rq.updated_at = now
        accepted.append(qid)
        append_event(db, project.id, "answer_received", {
            "round_id": round_obj.id, "round_question_id": rq.id, "question_id": qid,
            "status": rq.status, "revision": revision,
        }, round_id=round_obj.id)

    # A new round's answers are the current evidence for the same decision/question: earlier
    # rounds' answers stay as history but their evidence sources leave the active analysis set
    # BEFORE this revalidation analyses the sources, so the regenerated brief reflects the
    # latest verified evidence only.
    all_rounds = list(db.scalars(select(ClarificationRound).where(ClarificationRound.project_id == project.id)))
    for other_rnd in all_rounds:
        if other_rnd.id == round_obj.id or other_rnd.round_number >= round_obj.round_number:
            continue
        for other_rq in db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == other_rnd.id)):
            if other_rq.status in ("answered", "under_review", "needs_further_clarification", "resolved"):
                if _answer_superseded_in_later_round(db, other_rq, all_rounds):
                    _supersede_round_question(db, other_rq)

    analysis = create_analysis(db, project, "clarification_round")
    round_obj.analysis_after_id = None
    append_event(db, project.id, "round_updated", {
        "round_id": round_obj.id, "round_number": round_obj.round_number,
        "status": round_obj.status, "answered_question_ids": accepted,
    }, round_id=round_obj.id)
    response = {
        "accepted_question_ids": accepted,
        "round_id": round_obj.id,
        "round_number": round_obj.round_number,
        "analysis_id": analysis.id,
        "status": "accepted",
    }
    submission.response_snapshot = response
    db.flush()
    return response, analysis, True


def resolve_idempotent_submission(
    db: Session,
    round_obj: ClarificationRound,
    answers: list[dict],
    idempotency_key: str | None,
    settings: Settings,
) -> tuple[dict, bool] | None:
    """After a concurrent-insert IntegrityError, match the persisted submission by key + payload.

    Returns (response_snapshot, False) when the same submission already won the race, or raises
    IdempotencyConflictError when the key was reused with different answers.
    """
    key = (idempotency_key or "").strip()[:128]
    if not key:
        return None
    dedup: dict[str, str] = {}
    for item in answers:
        qid = str(item.get("question_id", "")).strip()
        text = str(item.get("answer_text", "")).strip()
        if qid and text:
            dedup[qid] = text
    if not dedup:
        return None
    payload = {"answers": [{"question_id": q, "answer_text": t} for q, t in sorted(dedup.items())]}
    phash = payload_hash(payload)
    existing = db.scalar(select(AnswerSubmission).where(
        AnswerSubmission.round_id == round_obj.id, AnswerSubmission.idempotency_key == key
    ))
    if existing is None:
        return None
    if existing.payload_hash != phash:
        raise IdempotencyConflictError("This submission key was already used with different answers.")
    return dict(existing.response_snapshot or {}), False


def close_round(db: Session, project: Project, round_obj: ClarificationRound, status: str = "closed") -> None:
    round_obj.status = status
    round_obj.closed_at = utcnow()
    project.version += 1
    project.updated_at = utcnow()
    append_event(db, project.id, "round_updated", {
        "round_id": round_obj.id, "round_number": round_obj.round_number, "status": status,
    }, round_id=round_obj.id)
    db.flush()


def revoke_share_token(db: Session, project: Project, token_id: str, reason: str = "revoked_by_owner") -> ShareToken:
    token = db.get(ShareToken, token_id)
    if token is None or token.project_id != project.id:
        raise ProjectNotFoundError("Share link not found.")
    if token.revoked_at is None:
        token.revoked_at = utcnow()
        token.revoked_reason = reason
        append_event(db, project.id, "share_token_revoked", {"token_id": token.id, "round_id": token.round_id}, round_id=token.round_id)
        db.flush()
    return token


def rotate_share_token(db: Session, project: Project, token_id: str, settings: Settings) -> tuple[ShareToken, str]:
    old = db.get(ShareToken, token_id)
    if old is None or old.project_id != project.id:
        raise ProjectNotFoundError("Share link not found.")
    revoke_share_token(db, project, token_id, reason="rotated")
    raw = generate_secret_token()
    new = ShareToken(
        project_id=project.id, round_id=old.round_id, token_hash=hash_token(raw),
        expires_at=old.expires_at, created_at=utcnow(),
    )
    db.add(new)
    db.flush()
    return new, raw


# --------------------------------------------------------------------------- project state

def _analysis_row(db: Session, project: Project) -> Analysis | None:
    if project.current_analysis_id:
        row = db.get(Analysis, project.current_analysis_id)
        if row is not None:
            return row
    return db.scalar(select(Analysis).where(Analysis.project_id == project.id).order_by(Analysis.version_number.desc()))


def _latest_analysis_any_status(db: Session, project: Project) -> Analysis | None:
    return db.scalar(select(Analysis).where(Analysis.project_id == project.id).order_by(Analysis.version_number.desc()))


def clarification_progress(questions: list[dict], analysis_status: str, has_rounds: bool) -> dict:
    """Separate "responses received" from "questions resolved" using real persisted state."""
    live = [q for q in questions if q.get("status") != "withdrawn"]
    total = len(live)
    answered_statuses = {"answered", "under_review", "resolved", "needs_further_clarification", "superseded"}
    answered = sum(1 for q in live if (q.get("answer_text") or "").strip() or q.get("status") in answered_statuses)
    resolved = sum(1 for q in live if q.get("status") == "resolved")
    needs_follow_up = sum(1 for q in live if q.get("status") == "needs_further_clarification")
    under_review = sum(1 for q in live if q.get("status") in ("answered", "under_review"))
    awaiting = sum(1 for q in live if q.get("status") == "shared")
    not_shared = sum(1 for q in live if q.get("status") == "pending")
    revalidating = analysis_status in ("queued", "running") and (answered > 0 or has_rounds)
    if total == 0:
        status = "no_questions"
    elif revalidating:
        status = "revalidation_in_progress"
    elif answered == 0:
        status = "awaiting_responses"
    elif answered < total:
        status = "partially_answered"
    elif under_review > 0:
        status = "all_responses_received"
    elif resolved == total:
        status = "fully_resolved"
    elif resolved == 0:
        status = "further_clarification_required"
    else:
        status = "partially_resolved"
    labels = {
        "no_questions": "No clarification questions",
        "awaiting_responses": "Awaiting responses",
        "partially_answered": "Partially answered",
        "revalidation_in_progress": "Revalidation in progress",
        "all_responses_received": "All responses received — review pending",
        "further_clarification_required": "Further clarification required",
        "partially_resolved": "Partially resolved",
        "fully_resolved": "Fully resolved",
    }
    return {
        "responses_received": answered,
        "questions_resolved": resolved,
        "questions_total": total,
        "needs_further_clarification": needs_follow_up,
        "awaiting_responses": awaiting,
        "not_shared": not_shared,
        "unanswered": max(0, total - answered),
        "status": status,
        "status_label": labels[status],
        "responses_complete": total > 0 and answered == total,
        "fully_resolved": total > 0 and resolved == total,
    }


def brief_readiness(analysis: dict | None, progress: dict) -> dict:
    """Readiness of the brief from real unresolved decisions (never claims client approval)."""
    if analysis is None:
        return {"ready": False, "blocking_decisions": 0, "unresolved_questions": 0, "label": "Draft Brief — Clarification Pending", "detail": ""}
    missing = list(analysis.get("missing_decisions", []) or [])
    contradictions = list(analysis.get("contradictions", []) or [])
    unclear = list(analysis.get("unclear_requirements", []) or [])
    blocking = [m for m in missing if m.get("priority") == "blocker"]
    unresolved_questions = max(0, progress.get("questions_total", 0) - progress.get("questions_resolved", 0))
    blocking_count = len(blocking) + len(contradictions)
    ready = (
        len(missing) == 0
        and len(contradictions) == 0
        and len(unclear) == 0
        and unresolved_questions == 0
        and progress.get("status") not in ("revalidation_in_progress", "awaiting_responses", "partially_answered")
    )
    if ready:
        return {
            "ready": True,
            "blocking_decisions": 0,
            "unresolved_questions": 0,
            "missing_decisions": 0,
            "contradictions": 0,
            "unclear_requirements": 0,
            "label": "Ready for Final Review",
            "detail": "All required decisions are resolved with the client's verified answers. Review the brief and confirm the scope before sending.",
        }
    parts: list[str] = []
    if blocking_count:
        parts.append(f"{blocking_count} blocking decision{'s' if blocking_count != 1 else ''}")
    if len(missing) > blocking_count:
        other = len(missing) - blocking_count
        parts.append(f"{other} other missing decision{'s' if other != 1 else ''}")
    if unclear:
        parts.append(f"{len(unclear)} unclear requirement{'s' if len(unclear) != 1 else ''}")
    if unresolved_questions:
        parts.append(f"{unresolved_questions} unresolved question{'s' if unresolved_questions != 1 else ''}")
    if progress.get("status") == "revalidation_in_progress":
        parts.append("revalidation in progress")
    detail = (" and ".join(parts[:2]) + (", " + ", ".join(parts[2:]) if len(parts) > 2 else "") + " remain. Review these before finalizing the project scope.") if parts else "Review the unresolved items before finalizing the project scope."
    return {
        "ready": False,
        "blocking_decisions": blocking_count,
        "unresolved_questions": unresolved_questions,
        "missing_decisions": len(missing),
        "contradictions": len(contradictions),
        "unclear_requirements": len(unclear),
        "label": "Draft Brief — Clarification Pending",
        "detail": detail[0].upper() + detail[1:] if detail else detail,
    }


def project_state(db: Session, project: Project) -> dict:
    latest = _latest_analysis_any_status(db, project)
    current = _analysis_row(db, project)
    sources = active_sources(db, project.id)
    rounds = list(db.scalars(select(ClarificationRound).where(ClarificationRound.project_id == project.id).order_by(ClarificationRound.round_number)))
    questions_rows = []
    if current is not None and current.status == "completed":
        questions_rows = list(db.scalars(select(Question).where(Question.analysis_id == current.id).order_by(Question.created_at)))

    # Latest round status per question
    rq_all = list(db.scalars(
        select(RoundQuestion).join(ClarificationRound, RoundQuestion.round_id == ClarificationRound.id)
        .where(ClarificationRound.project_id == project.id).order_by(RoundQuestion.created_at)
    ))
    round_by_id = {r.id: r for r in rounds}
    latest_rq_by_qid: dict[str, tuple[RoundQuestion, ClarificationRound]] = {}
    latest_rq_by_key: dict[str, tuple[RoundQuestion, ClarificationRound]] = {}
    for rq in sorted(rq_all, key=lambda row: (round_by_id.get(row.round_id).round_number if round_by_id.get(row.round_id) else 0, row.created_at)):
        r = round_by_id.get(rq.round_id)
        if r is not None:
            latest_rq_by_qid[rq.question_id] = (rq, r)
            snap = rq.question_snapshot or {}
            key = snap.get("question_key", "")
            if key:
                latest_rq_by_key[key] = (rq, r)
            text_key = normalize_ws(snap.get("question", "")).lower()
            if text_key:
                latest_rq_by_key[f"text:{text_key}"] = (rq, r)

    questions: list[dict] = []
    for q in questions_rows:
        entry = {
            "id": q.id,
            "question_key": q.question_key,
            "priority": q.priority,
            "kind": q.kind,
            "question": q.question,
            "why_it_matters": q.why_it_matters,
            "related_requirement_ids": list(q.related_requirement_ids or []),
            "related_decision_key": q.related_decision_key,
            "source_quotes": list(q.source_quotes or []),
            "status": "pending",
            "round_id": "",
            "round_number": None,
            "resolution_summary": "",
            "answer_text": "",
        }
        pair = (
            latest_rq_by_qid.get(q.id)
            or latest_rq_by_key.get(q.question_key)
            or latest_rq_by_key.get(f"text:{normalize_ws(q.question).lower()}")
        )
        if pair is not None:
            rq, r = pair
            ans = current_answer_for(db, rq.id)
            entry.update({
                "status": rq.status,
                "round_id": r.id,
                "round_number": r.round_number,
                "resolution_summary": rq.resolution_summary or "",
                "answer_text": ans.answer_text if ans is not None else "",
            })
        questions.append(entry)

    brief_versions = list(db.scalars(select(BriefVersion).where(BriefVersion.project_id == project.id).order_by(BriefVersion.version_number.desc())))
    current_brief = next((v for v in brief_versions if v.status == "current"), None)
    pending_brief = next((v for v in brief_versions if v.status == "pending_review"), None)
    tokens = list(db.scalars(select(ShareToken).where(ShareToken.project_id == project.id).order_by(ShareToken.created_at.desc())))

    # Progress counts the questions actually shared with the client (the latest round per
    # logical question). Before any round exists, it reflects the pending analysis questions.
    shared_panel: list[dict] = []
    if rounds:
        seen: dict[str, dict] = {}
        for rq in sorted(rq_all, key=lambda row: (round_by_id.get(row.round_id).round_number if round_by_id.get(row.round_id) else 0, row.created_at)):
            snap = rq.question_snapshot or {}
            ident = snap.get("question_key") or f"text:{normalize_ws(snap.get('question', '')).lower()}"
            if not ident:
                continue
            ans = current_answer_for(db, rq.id)
            seen[ident] = {
                "status": rq.status,
                "answer_text": ans.answer_text if ans is not None else "",
            }
        shared_panel = list(seen.values())
    else:
        shared_panel = [{"status": q.get("status", "pending"), "answer_text": q.get("answer_text", "")} for q in questions]
    _progress = clarification_progress(
        shared_panel,
        latest.status if latest is not None else "none",
        bool(rounds),
    )

    return {
        "project": {
            "id": project.id,
            "title": project.title,
            "project_type": project.project_type,
            "version": project.version,
            "current_analysis_id": project.current_analysis_id,
            "current_brief_version_id": project.current_brief_version_id,
            "created_at": iso(project.created_at),
            "updated_at": iso(project.updated_at),
        },
        "analysis_id": latest.id if latest is not None else None,
        "analysis_status": latest.status if latest is not None else "none",
        "analysis_version": latest.version_number if latest is not None else 0,
        "analysis_error": (
            {"code": latest.error_code or "analysis_failed", "message": latest.error_message or "Analysis failed."}
            if latest is not None and latest.status in ("failed", "interrupted") else None
        ),
        "analysis": current.result if current is not None and current.status == "completed" else None,
        "sources": [serialize_source(s) for s in sources],
        "questions": questions,
        "rounds": [serialize_round(db, r) for r in rounds],
        "clarification": _progress,
        "brief_readiness": brief_readiness(
            current.result if current is not None and current.status == "completed" else None,
            _progress,
        ),
        "server_time": iso(utcnow()),
        "brief_versions": [serialize_brief_version(v) for v in brief_versions],
        "current_brief": serialize_brief_version(current_brief, include_markdown=True) if current_brief is not None else None,
        "pending_brief": serialize_brief_version(pending_brief, include_markdown=True) if pending_brief is not None else None,
        "share_tokens": [serialize_share_token(t) for t in tokens],
    }


def project_summary(db: Session, project: Project) -> dict:
    latest = _latest_analysis_any_status(db, project)
    current = _analysis_row(db, project)
    source_count = db.scalar(select(func.count()).select_from(Source).where(Source.project_id == project.id, Source.status == "active")) or 0
    analysis = current.result if current is not None and current.status == "completed" else None
    return {
        "id": project.id,
        "title": project.title,
        "project_type": project.project_type,
        "status": latest.status if latest is not None else "none",
        "updated_at": iso(project.updated_at),
        "created_at": iso(project.created_at),
        "source_count": int(source_count),
        "confirmed_count": len(analysis.get("confirmed_requirements", [])) if analysis else 0,
        "question_count": len(analysis.get("questions", [])) if analysis else 0,
    }


def find_previous_analysis_result(db: Session, project: Project, current_analysis_id: str) -> AnalysisResponse | None:
    prev = db.scalar(
        select(Analysis).where(
            Analysis.project_id == project.id,
            Analysis.id != current_analysis_id,
            Analysis.status == "completed",
        ).order_by(Analysis.version_number.desc())
    )
    if prev is None or not prev.result:
        return None
    try:
        return AnalysisResponse.model_validate(prev.result)
    except Exception:  # noqa: BLE001
        return None


def answer_texts_for_project(db: Session, project_id: str) -> list[str]:
    """Current client answers (latest round per question/decision); historical answers stay queryable."""
    rows = db.scalars(
        select(ClientAnswer).where(ClientAnswer.project_id == project_id, ClientAnswer.is_current.is_(True))
        .order_by(ClientAnswer.created_at)
    )
    out: list[str] = []
    for answer in rows:
        rq = db.get(RoundQuestion, answer.round_question_id)
        if rq is None or rq.status == "superseded":
            continue
        out.append(answer.answer_text)
    return out


def resolved_question_identities(db: Session, project_id: str) -> dict:
    """Questions/decisions already genuinely resolved by the client in this project.

    Returns normalized question keys, normalized texts, and decision keys. Used to keep
    resolved questions out of later rounds while preserving distinct open questions.
    """
    from app.services.question_engine import _decision_intent

    rows = list(db.scalars(
        select(RoundQuestion).join(ClarificationRound, RoundQuestion.round_id == ClarificationRound.id)
        .where(ClarificationRound.project_id == project_id, RoundQuestion.status == "resolved")
    ))
    keys: set[str] = set()
    texts: set[str] = set()
    decisions: set[str] = set()
    intents: set[str] = set()
    for rq in rows:
        ans = current_answer_for(db, rq.id)
        if ans is None:
            continue
        # Superseded answers never suppress future questions.
        snap = rq.question_snapshot or {}
        qkey = snap.get("question_key", "")
        text = normalize_ws(snap.get("question", "")).lower()
        dkey = snap.get("related_decision_key", "")
        if qkey:
            keys.add(qkey)
        if text:
            texts.add(text)
        if dkey:
            decisions.add(dkey)
        # Suppress by decision intent: a resolved budget/backend/etc. question is not asked
        # again in a later round. Unlinked vague-term questions only map to design_direction,
        # which is specific enough to use here.
        intent = _decision_intent(snap.get("question", ""), dkey, "")
        if intent:
            intents.add(intent)
    return {"keys": keys, "texts": texts, "decisions": decisions, "intents": intents}


def questions_already_resolved(question_keys: list[str], question_texts: list[str], resolved: dict) -> bool:
    """True when any identity matches a genuinely resolved question/decision."""
    for key in question_keys:
        if key and key in resolved.get("keys", set()):
            return True
    for text in question_texts:
        if text and normalize_ws(text).lower() in resolved.get("texts", set()):
            return True
    return False


def requirements_for_analysis(db: Session, analysis_id: str) -> list[Requirement]:
    return list(db.scalars(select(Requirement).where(Requirement.analysis_id == analysis_id)))


def resolved_statements_for_project(db: Session, project_id: str) -> list[str]:
    """Original statements whose contradiction was resolved by a client clarification answer.

    Includes contradictions already marked resolved and ones whose current answer explicitly
    decides the conflict (so the same revalidation job that evaluates the answer does not keep
    reporting the superseded conflict).
    """
    rounds = list(db.scalars(select(ClarificationRound).where(ClarificationRound.project_id == project_id).order_by(ClarificationRound.round_number)))
    latest_answered = max(
        (r.round_number for r in rounds if any(
            rq.status not in ("shared", "pending") for rq in db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == r.id))
        )),
        default=0,
    )
    rows = db.scalars(
        select(RoundQuestion).join(ClarificationRound, RoundQuestion.round_id == ClarificationRound.id)
        .where(
            ClarificationRound.project_id == project_id,
            RoundQuestion.status.in_(("resolved", "answered", "under_review")),
        )
    )
    statements: list[str] = []
    round_number_by_id = {r.id: r.round_number for r in rounds}
    for rq in rows:
        snap = rq.question_snapshot or {}
        if snap.get("kind") != "contradiction":
            continue
        # Only the latest answered round's decision on the conflict is current evidence.
        if latest_answered and round_number_by_id.get(rq.round_id, 0) < latest_answered:
            continue
        originals = [q for q in (snap.get("source_quotes") or []) if q]
        if rq.status != "resolved":
            ans = current_answer_for(db, rq.id)
            if ans is None or not _answer_decides_conflict(ans.answer_text, originals):
                continue
        for q in originals:
            if q not in statements:
                statements.append(q)
    return statements


# --------------------------------------------------------------------------- clarification resolution

_TENTATIVE_RE = re.compile(
    r"(?i)\b(?:not\s+sure|unsure|don'?t\s+know|do\s+not\s+know|no\s+idea|idk|maybe|perhaps|possibly|"
    r"you\s+decide|whatever|anything|doesn'?t\s+matter|does\s+not\s+matter|if\s+possible|tbd|tba|tbc|"
    r"to\s+be\s+(?:decided|confirmed|determined|discussed)|will\s+(?:decide|tell|confirm|share)\s+later|"
    r"later\s+on|not\s+now|we'?ll\s+see|no\s+idea)\b"
)

_PLACEHOLDER_ANSWER_RE = re.compile(
    r"(?i)^\s*(?:n\.?\s*/?\s*a\.?|na|n/a|none|nil|nothing|nil|unknown|pending|skip|no\s+comment|"
    r"tbd|tba|tbc|not\s+sure|unsure|idk|maybe|perhaps|possibly|later(?:\s+on)?|not\s+now|"
    r"to\s+be\s+(?:decided|confirmed|determined|discussed)|unknown|none|nil|nothing|anything|whatever|"
    r"you\s+decide|you\s+choose|doesn'?t\s+matter|does\s+not\s+matter|we'?ll\s+see|no\s+comment|skip|"
    r"test(?:ing)?|asdf\w*|qwerty\w*|zxcv\w*|lorem\s+ipsum|[x.\-?_ ]+|\?+)\s*[.!?]*\s*$"
)

_NA_ANSWER_RE = re.compile(
    r"(?i)^\s*(?:not\s+applicable|does\s+not\s+apply|doesn'?t\s+apply|n/?a\s*[-–—:]?\s*not\s+applicable|no,?\s*not\s+applicable)\s*[.!?]*\s*$"
)

_BARE_YES_NO_RE = re.compile(
    r"(?i)^\s*(?:yes|no|yeah|yep|yup|nope|nah|sure|ok|okay|correct|right|definitely|absolutely|not\s+really|of\s+course)\s*[.!?]*\s*$"
)

_CONCRETE_MEASURE_RE = re.compile(
    r"(?i)(?:₹|rs\.?|inr|\$|usd|€|£)\s*\d|\b\d[\d,.]*\s*(?:k|thousand|lakhs?|lacs?|crores?|rupees?|inr|usd|dollars?)\b|"
    r"\b\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)(?:\s+\d{4})?\b|"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}(?:,?\s+\d{4})?|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b|"
    r"\b(?:within|in|by|for)\s+\d+\s+(?:days?|weeks?|months?|years?)\b|"
    r"\b(new|existing|already|have|host|build|create|use|using|include|build|managed|setup|set\s+up|purchase|buy|own)\b|"
    r"\b[a-z0-9-]+\.(?:com|in|io|co|org|net|app|ai|dev)\b"
)

_TOPIC_STOP = {
    "should", "would", "could", "please", "explain", "describe", "provide", "tell", "share",
    "specific", "exactly", "question", "answer", "project", "website", "software", "solution",
    "options", "option", "detail", "details", "information", "about", "which", "what", "when",
    "where", "who", "why", "how", "does", "this", "that", "these", "those", "your", "their",
    "there", "with", "from", "into", "have", "been", "will", "they", "them", "more", "most",
    "much", "many", "some", "such", "very", "just", "like", "also", "only", "other", "first",
    "version", "need", "needs", "want", "wants", "include", "includes", "including", "part",
}


def _answer_topic_tokens(text: str) -> set[str]:
    from app.utils.text import content_tokens

    return {t for t in content_tokens(text) if t not in _TOPIC_STOP}


def _looks_random_answer(text: str) -> bool:
    """Detect keyboard-mashing / repeated-character gibberish (e.g. 'asdfgh', 'zzzzzz', 'sdjfh ksdjf')."""
    words = re.findall(r"[A-Za-z]+", text or "")
    if not words:
        return False
    letters = "".join(words).lower()
    if len(letters) >= 4 and re.search(r"([a-z])\1{3,}", letters):
        return True
    vowels = len(re.findall(r"[aeiouy]", letters))
    if len(letters) >= 5 and vowels == 0:
        return True
    # Every word of 3+ letters has no vowel at all (e.g. "sdjfh ksdjf").
    long_words = [w for w in words if len(w) >= 3]
    if long_words and all(not re.search(r"[aeiouy]", w.lower()) for w in long_words):
        return True
    # One long vowel-poor letter run (e.g. "asdfghjkl", "qwrtypsdf") looks like keyboard mash.
    if len(words) == 1 and len(letters) >= 8 and vowels / max(1, len(letters)) < 0.2:
        return True
    return False


def _is_simple_yes_no_question(question: str) -> bool:
    ql = (question or "").strip().lower()
    if not re.match(r"^(?:do|does|did|is|are|should|shall|will|would|can|could|have|has|must)\b", ql):
        return False
    if re.search(r"\bor\b", ql):
        return False
    if re.search(r"\band\s+(?:should|do|does|is|are|will|would|can|could|what|which|who|how|when|where)\b", ql):
        return False
    if re.search(r"\b(?:what|which|when|where|who|how|why)\b", ql):
        return False
    if ql.count("?") > 1:
        return False
    return True


def _not_applicable_allowed(question: str, decision_key: str, intent: str) -> bool:
    """'Not applicable' is a legitimate decision only for an optional capability question,
    not for a core either-or decision or a budget/timeline question."""
    if intent in ("budget", "timeline"):
        return False
    ql = (question or "").strip().lower()
    if re.search(r"\b(?:what|which|when|where|who|how)\b", ql):
        return False
    if re.search(r"\bor\b", ql) or ql.count("?") > 1:
        return False
    if re.search(r"\band\s+(?:should|do|does|is|are|will|would|can|could)\b", ql):
        return False
    if "backend" in decision_key.lower() and "already" in ql:
        return False
    return bool(re.match(r"^(?:do|does|should|will|would|must|is|are|can|could|have|has)\b", ql))


def _decision_intent_for_snap(snap: dict) -> str:
    from app.services.question_engine import _decision_intent

    key = str(snap.get("related_decision_key", "") or "")
    question = str(snap.get("question", "") or "")
    kind = str(snap.get("kind", "") or "")
    intent = _decision_intent(question, key, "")
    if intent:
        return intent
    if kind == "contradiction":
        ql = question.lower()
        if "payment" in ql or "pay" in ql:
            return "payments"
        if "account" in ql or "login" in ql:
            return "accounts_login"
        if "deadline" in ql or "timeline" in ql:
            return "timeline"
        if "mobile app" in ql or "app" in ql:
            return "app_store_accounts"
    return ""


def _has_answer_evidence(answer: str, snap: dict, intent: str) -> tuple[bool, str]:
    """Context-aware sufficiency check for one submitted answer."""
    text = (answer or "").strip()
    if not text:
        return False, "The answer is empty. Ask for a specific, concrete answer."
    if _looks_random_answer(text):
        return False, "The answer does not contain a usable decision. Ask for a specific, concrete answer."
    if _PLACEHOLDER_ANSWER_RE.match(text):
        return False, "The answer is too vague or undecided to resolve this question. Ask for a specific, concrete answer."
    if _TENTATIVE_RE.search(text):
        return False, "The answer is still tentative or undecided, so the question cannot be marked resolved."
    question = str(snap.get("question", "") or "")
    decision_key = str(snap.get("related_decision_key", "") or "")
    kind = str(snap.get("kind", "") or "open_question")
    if _NA_ANSWER_RE.match(text):
        if _not_applicable_allowed(question, decision_key, intent):
            return True, ""
        return False, "\"Not applicable\" does not decide this question; ask the client which option applies."
    if _BARE_YES_NO_RE.match(text):
        if _is_simple_yes_no_question(question):
            return True, ""
        return False, "A yes/no answer is ambiguous for this question; ask the client to state which option applies."
    # Context-specific concrete evidence.
    if intent == "budget":
        if _MONEY_RE.search(text) or re.search(r"(?i)\b(?:no\s+(?:fixed|set|specific)?\s*budget|open\s+to\s+(?:quotes|suggestions)|flexible\s+budget|budget\s+is\s+flexible)\b", text):
            return True, ""
        return False, "The answer does not state a budget figure or a clear budget decision."
    if intent == "timeline":
        if _DATE_OR_DURATION_RE.search(text) or re.search(r"(?i)\b(?:fixed|flexible|no\s+rush|no\s+fixed\s+deadline|at\s+launch)\b", text):
            return True, ""
        return False, "The answer does not state a clear date or timeline decision."
    # Topic relevance: the answer must address the question (or carry a concrete value).
    topic_source = " ".join(
        [question, decision_key.replace("_", " "), " ".join(snap.get("source_quotes") or [])]
    )
    q_tokens = _answer_topic_tokens(topic_source)
    a_tokens = _answer_topic_tokens(text)
    overlap = q_tokens & a_tokens
    concrete = bool(_CONCRETE_MEASURE_RE.search(text))
    # A list of two or more named items (pages, languages, channels) is concrete even without overlap.
    item_list = bool(re.search(r"(?i)\b[A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+)?\s*(?:,\s*(?:and\s+)?|and\s+)[A-Z][A-Za-z0-9]+", text))
    if not overlap and not concrete and not item_list:
        return False, "The answer does not appear to address this question. Ask for a specific answer about it."
    # Ambiguity-prone single generic words ("yes", "good", "fine" are handled above).
    if len(a_tokens) == 0 and len(text.split()) <= 2 and not concrete:
        return False, "The answer is too brief to resolve this question. Ask for a specific, concrete answer."
    if kind == "contradiction":
        # Contradiction resolution additionally requires an explicit side to be chosen later.
        return True, ""
    return True, ""


def _is_substantive_answer(text: str, snap: dict | None = None) -> tuple[bool, str]:
    return _has_answer_evidence(text or "", snap or {}, _decision_intent_for_snap(snap or {}))


_CONFLICT_DECISION_RE = re.compile(
    r"(?i)\b(?:only\s+submit\s+orders|pay\s+(?:outside|offline|in\s+person|cash|on\s+delivery)|no\s+online\s+payments?|"
    r"not\s+accept\s+(?:online\s+)?payments?|without\s+(?:online\s+)?payments?|no\s+accounts?|without\s+(?:user\s+)?accounts?|"
    r"guest\s+checkout|do\s+not\s+need\s+accounts?|no\s+(?:mobile\s+)?app|"
    r"fixed\s+deadline|deadline\s+is\s+fixed|flexible\s+timeline|no\s+rush|"
    r"yes[,.]?\s*(?:we\s+)?(?:want|need|do\s+want)\b|no[,.]?\s*(?:we\s+)?(?:don'?t|do\s+not)\s+(?:want|need)\b)"
)


_DATE_OR_DURATION_RE = re.compile(
    r"(?i)\b(?:\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)|"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|"
    r"(?:within|in|by)\s+\d+\s+(?:days?|weeks?|months?)|\b\d+\s+(?:days?|weeks?|months?)\b)\b"
)
_MONEY_RE = re.compile(r"(?i)(?:₹|rs\.?|inr|\$|usd|€|£)\s*\d|\b\d[\d,.]*\s*(?:k|thousand|lakhs?|lacs?|crores?|rupees?|inr|usd|dollars?)\b")


def _answer_resolves_vague(old_req, answer_text: str) -> bool:
    """True when a concrete answer addresses the vague wording of an unclear requirement."""
    flags = set(getattr(old_req, "review_flags", []) or [])
    if "vague_wording" not in flags:
        return False
    text = answer_text or ""
    category = (getattr(old_req, "category", "") or "").lower()
    title = (getattr(old_req, "title", "") or "").lower()
    if category == "commerce" or "budget" in title:
        return bool(_MONEY_RE.search(text))
    if "deadline" in title or "timeline" in title:
        return bool(_DATE_OR_DURATION_RE.search(text))
    # Design / usability / performance: a substantive answer with a concrete reference or number.
    return bool(_MONEY_RE.search(text) or _DATE_OR_DURATION_RE.search(text) or re.search(r"(?i)\b(?:like|similar to|reference|for example|e\.g\.)\b", text))


def _answer_decides_conflict(answer_text: str, original_statements: list[str]) -> bool:
    """True when the client's answer explicitly chooses a side of a contradiction."""
    if not answer_text or not _CONFLICT_DECISION_RE.search(answer_text):
        return False
    # The answer must be about the same topic as the conflicting statements.
    answer_tokens = set(content_tokens(answer_text))
    topic_tokens: set[str] = set()
    for stmt in original_statements:
        topic_tokens |= set(content_tokens(stmt))
    return bool(answer_tokens & topic_tokens)


def _norm(text: str) -> str:
    return normalize_ws(text or "").lower()


def _overlaps_text(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    return na in nb or nb in na


def evaluate_round_resolutions(db: Session, project: Project, analysis: Analysis, result: AnalysisResponse) -> int:
    """Update question statuses for answered questions after revalidation.

    An answered question is resolved only when the new evidence genuinely addresses it.
    Returns the number of round questions updated.
    """
    all_rounds = list(db.scalars(select(ClarificationRound).where(
        ClarificationRound.project_id == project.id
    ).order_by(ClarificationRound.round_number)))
    rounds = [r for r in all_rounds if r.status == "open"]
    if not rounds:
        return 0
    # The latest round with an active token/answers is the one whose answers are current evidence.
    latest_answered_round_number = max(
        (r.round_number for r in all_rounds if r.status == "open" and any(
            rq.status not in ("shared", "pending") for rq in db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == r.id))
        )),
        default=0,
    )
    updated_a = 0
    # Older rounds stay as immutable history (their answer text is never overwritten), but once a
    # later round answers the same question/decision the older answer is superseded: its status
    # changes and its evidence source leaves the active analysis sources so the latest verified
    # evidence wins.
    for rnd in all_rounds:
        if rnd.round_number >= latest_answered_round_number:
            continue
        for rq in db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == rnd.id)):
            if rq.status in ("answered", "under_review", "needs_further_clarification", "resolved"):
                if _answer_superseded_in_later_round(db, rq, all_rounds):
                    _supersede_round_question(db, rq)
                    updated_a += 1
    db.flush()
    prev_result = find_previous_analysis_result(db, project, analysis.id)
    prev_req_by_id = {}
    if prev_result is not None:
        for r in list(prev_result.confirmed_requirements) + list(prev_result.unclear_requirements):
            prev_req_by_id[r.id] = r
    new_reqs = list(result.confirmed_requirements) + list(result.unclear_requirements)
    new_missing_keys = {m.key for m in result.missing_decisions}
    updated = 0
    for rnd in rounds:
        rqs = list(db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == rnd.id)))
        any_answered = False
        current_rows = list(db.scalars(select(Question).where(Question.analysis_id == analysis.id)))
        current_keys = {q.question_key for q in current_rows}
        current_texts = {normalize_ws(q.question).lower() for q in current_rows}
        answered_keys_elsewhere: set[str] = set()
        for other_rnd in rounds:
            if other_rnd.id == rnd.id:
                continue
            for other_rq in db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == other_rnd.id, RoundQuestion.status != "shared")):
                k = (other_rq.question_snapshot or {}).get("question_key", "")
                if k:
                    answered_keys_elsewhere.add(k)
        for rq in rqs:
            snap_key = (rq.question_snapshot or {}).get("question_key", "")
            snap_text = normalize_ws((rq.question_snapshot or {}).get("question", "")).lower()
            if rq.status == "shared" and snap_key and snap_key not in current_keys and snap_text not in current_texts and snap_key not in answered_keys_elsewhere:
                # The client never answered and revalidation removed the question: it no longer applies.
                rq.status = "withdrawn"
                rq.resolution_summary = "No longer applicable after revalidation."
                rq.updated_at = utcnow()
                updated += 1
                continue
            if rq.status not in ("answered", "under_review"):
                continue
            any_answered = True
            ans = current_answer_for(db, rq.id)
            if ans is None:
                continue
            if rnd.round_number < latest_answered_round_number and _answer_superseded_in_later_round(db, rq, all_rounds):
                _supersede_round_question(db, rq)
                updated += 1
                continue
            rq.status = "under_review"
            db.flush()
            snap = rq.question_snapshot or {}
            kind = snap.get("kind", "open_question")
            ok, why = _is_substantive_answer(ans.answer_text, snap)
            resolved = False
            summary = ""
            if not ok:
                resolved = False
                summary = why
            elif kind == "contradiction":
                # The answer is new evidence from the client. It resolves the conflict only when it
                # explicitly chooses a side; then the original conflicting statements are superseded.
                # Otherwise the conflict remains flagged if revalidation still reports it.
                answer_text = ans.answer_text or ""
                originals = [q for q in (snap.get("source_quotes") or []) if q]
                original_spans = [q for q in originals if not _overlaps_text(q, answer_text)]
                decided = _answer_decides_conflict(answer_text, original_spans)
                if decided:
                    still = False
                elif original_spans:
                    still = any(
                        any(_overlaps_text(o, c.quote_a) or _overlaps_text(o, c.quote_b) for o in original_spans)
                        for c in result.contradictions
                    )
                else:
                    still = bool(result.contradictions)
                if still:
                    resolved = False
                    summary = "A conflict involving these statements is still present after revalidation; the answer may not have chosen a side clearly."
                else:
                    resolved = True
                    summary = "The client's answer resolves this conflict; no matching contradiction remains after revalidation."
            elif kind == "missing_decision":
                key = snap.get("related_decision_key", "")
                if key and key in new_missing_keys:
                    resolved = False
                    summary = "The answer did not yet cover this missing decision; it remains open for follow-up."
                else:
                    resolved = True
                    summary = "The client's answer supplies this decision, so it is no longer a missing decision."
            elif kind in ("unclear_requirement", "open_question"):
                related_ids = snap.get("related_requirement_ids") or []
                old_reqs = [prev_req_by_id.get(rid) for rid in related_ids]
                old_reqs = [r for r in old_reqs if r is not None]
                # An answer that introduces a new vague term (e.g. "Maybe ... not sure") has not
                # resolved the question; the new ambiguity must be clarified.
                new_ambiguities = [
                    r for r in result.unclear_requirements
                    if "vague_wording" in r.review_flags
                    and any(_overlaps_text(t, ans.answer_text) for t in r.ambiguity_terms)
                    and any(ev.source_kind == "clarification_answer" for ev in r.evidence)
                ]
                if new_ambiguities:
                    resolved = False
                    terms = ", ".join(dict.fromkeys(t for r in new_ambiguities for t in r.ambiguity_terms))[:120]
                    summary = f"The answer still contains vague wording ({terms}); it needs a concrete answer."
                elif old_reqs:
                    still_unclear = False
                    now_confirmed = False
                    for old in old_reqs:
                        match = next(
                            (nr for nr in new_reqs if nr.title.strip().lower() == old.title.strip().lower()
                             or (nr.source_quote and _norm(nr.source_quote) == _norm(old.source_quote))),
                            None,
                        )
                        if match is None:
                            # The requirement disappeared; treat as resolved if the answer addressed its topic.
                            if not (set(content_tokens(ans.answer_text)) & set(content_tokens(f"{old.title} {old.description}"))):
                                still_unclear = True
                        elif match.final_classification.value == "confirmed":
                            now_confirmed = True
                        elif _answer_resolves_vague(old, ans.answer_text):
                            # The client's concrete answer supersedes the earlier vague wording.
                            now_confirmed = True
                        else:
                            still_unclear = True
                    if still_unclear:
                        resolved = False
                        summary = "The related requirement is still unclear after revalidation; further clarification is needed."
                    elif now_confirmed or not old_reqs:
                        resolved = True
                        summary = "The client's answer provides the missing detail, and the requirement is now confirmed."
                    else:
                        resolved = True
                        summary = "The client's answer addresses this question."
                else:
                    key = snap.get("related_decision_key", "")
                    if key and key in new_missing_keys:
                        resolved = False
                        summary = "The related decision is still missing after revalidation."
                    else:
                        resolved = True
                        summary = "The client's answer addresses this open question."
            else:
                resolved = True
                summary = "The client's answer addresses this question."
            rq.status = "resolved" if resolved else "needs_further_clarification"
            rq.resolution_summary = summary
            rq.resolved_by_answer_id = ans.id if resolved else None
            rq.resolved_at = utcnow() if resolved else None
            rq.updated_at = utcnow()
            updated += 1
        if any_answered or rnd.analysis_after_id is None:
            rnd.analysis_after_id = analysis.id
        db.flush()
    return updated + updated_a


def _answer_superseded_in_later_round(db: Session, rq: RoundQuestion, all_rounds: list[ClarificationRound]) -> bool:
    """True when a later open round asks the same decision/question and has an answer."""
    rnd = next((r for r in all_rounds if r.id == rq.round_id), None)
    if rnd is None:
        return False
    snap = rq.question_snapshot or {}
    dkey = snap.get("related_decision_key", "")
    qkey = snap.get("question_key", "")
    for other in all_rounds:
        if other.round_number <= rnd.round_number or other.status != "open":
            continue
        for other_rq in db.scalars(select(RoundQuestion).where(RoundQuestion.round_id == other.id)):
            if current_answer_for(db, other_rq.id) is None:
                continue
            osnap = other_rq.question_snapshot or {}
            if dkey and osnap.get("related_decision_key", "") == dkey:
                return True
            if qkey and osnap.get("question_key", "") == qkey:
                return True
    return False


def _supersede_round_question(db: Session, rq: RoundQuestion) -> None:
    """Mark an older round's answer as superseded by a later round (history kept, evidence inactive)."""
    if rq.status == "superseded":
        return
    rq.status = "superseded"
    rq.resolution_summary = "A later clarification round provides the current answer for this question; this answer is kept as history."
    rq.resolved_at = None
    rq.updated_at = utcnow()
    ans = current_answer_for(db, rq.id)
    if ans is not None:
        src = db.get(Source, ans.source_id)
        if src is not None and src.status == "active":
            src.status = "removed"
            src.removed_at = utcnow()
            src.meta = {**(src.meta or {}), "superseded_by_later_round": True}
