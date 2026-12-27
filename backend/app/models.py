"""SQLAlchemy 2 models for Round 3 persistent projects.

Design notes:
- IDs are UUID hex strings (portable across SQLite and PostgreSQL).
- JSON columns hold snapshots/metadata; queryable/versioned entities are normalized.
- Append-only history: answers keep revisions, briefs keep versions, analyses keep snapshots.
- Raw uploaded file bytes are never stored; only extracted text, provenance and checksums.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), default="Untitled project")
    project_type: Mapped[str] = mapped_column(String(40), default="general_software")
    # One browser owner key owns many projects (the browser sends the same bearer key on every
    # POST /api/projects), so the hash is indexed for lookups but is NOT unique.
    owner_key_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    current_analysis_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    current_brief_version_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="text")
    label: Mapped[str] = mapped_column(String(255), default="")
    content_text: Mapped[str] = mapped_column(Text, default="")
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    checksum: Mapped[str] = mapped_column(String(64), default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SourceSegment(Base):
    __tablename__ = "source_segments"
    __table_args__ = (
        UniqueConstraint("source_id", "ordinal", name="uq_source_segment_ordinal"),
        Index("ix_source_segment_source_start", "source_id", "start_offset"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(String(32), ForeignKey("sources.id", ondelete="CASCADE"), index=True, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(32), default="text_block")
    label: Mapped[str] = mapped_column(String(255), default="")
    speaker: Mapped[str] = mapped_column(String(120), default="")
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_offset: Mapped[int] = mapped_column(Integer, default=0)
    end_offset: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_analysis_project_version"),
        Index("ix_analysis_project_status", "project_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), default="initial")
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    source_manifest: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AnalysisSource(Base):
    __tablename__ = "analysis_sources"

    analysis_id: Mapped[str] = mapped_column(String(32), ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(32), ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True)
    source_checksum: Mapped[str] = mapped_column(String(64), default="")
    source_label: Mapped[str] = mapped_column(String(255), default="")
    source_kind: Mapped[str] = mapped_column(String(32), default="text")


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (
        Index("ix_requirement_analysis_class", "analysis_id", "final_classification"),
        Index("ix_requirement_project_stable", "project_id", "stable_key"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    analysis_id: Mapped[str] = mapped_column(String(32), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    stable_key: Mapped[str] = mapped_column(String(160), default="", index=True)
    origin_requirement_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), default="other")
    proposed_classification: Mapped[str] = mapped_column(String(20), default="unclear")
    final_classification: Mapped[str] = mapped_column(String(20), default="unclear")
    source_quote: Mapped[str] = mapped_column(Text, default="")
    quote_status: Mapped[str] = mapped_column(String(24), default="absent")
    is_inferred: Mapped[bool] = mapped_column(Boolean, default=False)
    constraints: Mapped[list] = mapped_column(JSON, default=list)
    ambiguity_terms: Mapped[list] = mapped_column(JSON, default=list)
    review_flags: Mapped[list] = mapped_column(JSON, default=list)
    classification_reasons: Mapped[list] = mapped_column(JSON, default=list)
    rationale: Mapped[str] = mapped_column(Text, default="")
    semantic: Mapped[list] = mapped_column(JSON, default=list)
    superseded_by_requirement_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_id: Mapped[str] = mapped_column(String(32), default="")
    source_label: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EvidenceReference(Base):
    __tablename__ = "evidence_references"
    __table_args__ = (
        Index("ix_evidence_analysis_owner", "analysis_id", "owner_type", "owner_ref"),
        Index("ix_evidence_source_start", "source_id", "start_offset"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    analysis_id: Mapped[str] = mapped_column(String(32), ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False)
    owner_type: Mapped[str] = mapped_column(String(32), nullable=False)
    owner_ref: Mapped[str] = mapped_column(String(64), default="")
    source_id: Mapped[str] = mapped_column(String(32), ForeignKey("sources.id", ondelete="CASCADE"), index=True, nullable=False)
    segment_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("source_segments.id", ondelete="SET NULL"), nullable=True)
    start_offset: Mapped[int] = mapped_column(Integer, default=0)
    end_offset: Mapped[int] = mapped_column(Integer, default=0)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    location_label: Mapped[str] = mapped_column(String(255), default="")
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    speaker: Mapped[str] = mapped_column(String(120), default="")
    image_region: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (Index("ix_question_project_key", "project_id", "question_key"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    analysis_id: Mapped[str] = mapped_column(String(32), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    question_key: Mapped[str] = mapped_column(String(200), default="", index=True)
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    kind: Mapped[str] = mapped_column(String(32), default="open_question")
    question: Mapped[str] = mapped_column(Text, default="")
    why_it_matters: Mapped[str] = mapped_column(Text, default="")
    related_requirement_ids: Mapped[list] = mapped_column(JSON, default=list)
    related_decision_key: Mapped[str] = mapped_column(String(120), default="")
    source_quotes: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClarificationRound(Base):
    __tablename__ = "clarification_rounds"
    __table_args__ = (UniqueConstraint("project_id", "round_number", name="uq_round_project_number"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="open")
    context_message: Mapped[str] = mapped_column(Text, default="")
    analysis_before_id: Mapped[str] = mapped_column(String(32), nullable=False)
    analysis_after_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RoundQuestion(Base):
    __tablename__ = "round_questions"
    __table_args__ = (
        UniqueConstraint("round_id", "question_id", name="uq_round_question"),
        Index("ix_round_question_round_status", "round_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    round_id: Mapped[str] = mapped_column(String(32), ForeignKey("clarification_rounds.id", ondelete="CASCADE"), index=True, nullable=False)
    question_id: Mapped[str] = mapped_column(String(32), ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    question_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    resolution_summary: Mapped[str] = mapped_column(Text, default="")
    resolved_by_answer_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AnswerSubmission(Base):
    __tablename__ = "answer_submissions"
    __table_args__ = (UniqueConstraint("round_id", "idempotency_key", name="uq_submission_round_key"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    round_id: Mapped[str] = mapped_column(String(32), ForeignKey("clarification_rounds.id", ondelete="CASCADE"), index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), default="")
    response_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClientAnswer(Base):
    __tablename__ = "client_answers"
    __table_args__ = (
        UniqueConstraint("round_question_id", "revision_number", name="uq_answer_revision"),
        Index("ix_answer_round_question", "round_id", "round_question_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    round_id: Mapped[str] = mapped_column(String(32), ForeignKey("clarification_rounds.id", ondelete="CASCADE"), index=True, nullable=False)
    round_question_id: Mapped[str] = mapped_column(String(32), ForeignKey("round_questions.id", ondelete="CASCADE"), index=True, nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, default=1)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str] = mapped_column(String(32), ForeignKey("sources.id", ondelete="CASCADE"), nullable=False)
    submission_id: Mapped[str] = mapped_column(String(32), ForeignKey("answer_submissions.id", ondelete="CASCADE"), nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ShareToken(Base):
    __tablename__ = "share_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    round_id: Mapped[str] = mapped_column(String(32), ForeignKey("clarification_rounds.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    use_count: Mapped[int] = mapped_column(Integer, default=0)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BriefVersion(Base):
    __tablename__ = "brief_versions"
    __table_args__ = (UniqueConstraint("project_id", "version_number", name="uq_brief_project_version"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    analysis_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), default="")
    markdown: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(24), default="generated")       # generated | manual_edit | regenerated
    status: Mapped[str] = mapped_column(String(24), default="current")         # current | pending_review | superseded
    parent_version_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    base_version_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Event(Base):
    __tablename__ = "events"
    # AUTOINCREMENT on SQLite guarantees event ids never repeat, even if old events are pruned
    # (SSE clients resume from Last-Event-ID, so ids must be monotonic for the life of the table).
    __table_args__ = (
        Index("ix_event_project_id", "project_id", "id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    round_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SemanticCache(Base):
    __tablename__ = "semantic_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    model: Mapped[str] = mapped_column(String(80), default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
