"""Owner-scoped project API and public client clarification API.

Routes:
- /api/projects/*           freelancer-facing (Authorization: Bearer <owner_key>)
- /api/client/{token}/*     public, token-scoped (no owner capabilities)

All errors use the existing structured {"error": {code, message, retryable, details}} shape.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings
from app.dependencies import enforce_rate_limit, get_db, get_project, require_owner_key
from app.models import Analysis, BriefVersion, ClarificationRound, Project, Source, utcnow
from app.schemas.analysis import ErrorDetail
from app.services import project_service as svc
from app.services.document_processor import extract_from_upload, extract_plain_text
from app.services.input_processor import process_input
from app.utils.errors import (
    AppError,
    DatabaseUnavailableError,
    InputValidationError,
    ProjectNotFoundError,
    TooManyFilesError,
)
from app.utils.logging import log_event


def _error_response(exc: AppError) -> JSONResponse:
    detail = ErrorDetail(code=exc.code, message=exc.message, retryable=exc.retryable, details=exc.details)
    headers: dict[str, str] = {}
    retry_after = exc.details.get("retry_after")
    if isinstance(retry_after, int):
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(status_code=exc.status_code, content={"error": detail.model_dump()}, headers=headers)


def _error_detail(exc: Exception) -> str:
    """Safe, parameter-free detail for logs (never includes SQL bind values or credentials)."""
    orig = getattr(exc, "orig", None)
    if orig is None:
        return ""
    # Driver-level message only (e.g. "UNIQUE constraint failed: projects.owner_key_hash");
    # the SQLAlchemy wrapper's str() would also include bound parameters (client text).
    return str(orig).splitlines()[0][:240]


def _db_unavailable(exc: Exception) -> AppError:
    """Map database failures to a retryable 503; real bugs stay a non-retryable 500.

    Only SQLAlchemy errors mean the database is unavailable. Wrapping every exception as
    "database temporarily unavailable" previously hid an integrity bug behind a misleading
    503 and a disabled Retry button.
    """
    if isinstance(exc, SQLAlchemyError):
        log_event("database_error", error=type(exc).__name__, detail=_error_detail(exc))
        return DatabaseUnavailableError(
            "The project database is temporarily unavailable. Your request was not saved — please retry."
        )
    log_event("unexpected_error", error=type(exc).__name__)
    return AppError(
        "Something went wrong on our side. Your request was not saved — please try again.",
        status_code=500,
    )


# =========================================================================== owner routes

router = APIRouter(tags=["projects"])


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _runner(request: Request):
    return request.app.state.job_runner


def _app_services(request: Request) -> dict:
    return getattr(request.app.state, "services", {}) or {}


@router.post("/projects")
async def create_project(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """Create a project from pasted text and/or uploaded files, then queue the first analysis."""
    settings = _settings(request)
    enforce_rate_limit(request, "project_create", limit=max(5, settings.rate_limit_per_minute))
    enforce_rate_limit(request, "upload", limit=settings.upload_rate_limit_per_minute)
    content_type = (request.headers.get("content-type") or "").lower()
    raw_owner = None
    if authorization and authorization.lower().startswith("bearer "):
        candidate = authorization.split(" ", 1)[1].strip()
        if candidate:
            raw_owner = candidate
    owner_key = raw_owner or svc.generate_secret_token()

    extracted: list[tuple[str, str, str, list, dict]] = []  # kind, label, text, segments, meta
    try:
        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            text_value = form.get("text")
            text = text_value if isinstance(text_value, str) else ""
            files = [f for f in form.getlist("files") if hasattr(f, "read")]
            if len(files) > settings.max_files_per_project:
                raise TooManyFilesError(f"Upload at most {settings.max_files_per_project} files per project.")
            if text.strip():
                # Legacy validation (min/max length) for the pasted text.
                process_input(text, settings)
                extracted.append(("text", "Client request", text.strip(), None, {}))
            ocr = _app_services(request).get("ocr")
            for f in files:
                data = await f.read(settings.max_upload_bytes + 1)
                hint = form.get("transcript_kind")
                kind_hint = hint if isinstance(hint, str) and hint == "transcript" else None
                source = await asyncio.wait_for(
                    asyncio.to_thread(extract_from_upload, f.filename, f.content_type, data, settings, ocr, kind_hint=kind_hint),
                    timeout=settings.processing_timeout_seconds + settings.gemini_timeout_seconds,
                )
                extracted.append((source.kind, source.label, source.text, source.segments, source.meta))
            if not extracted:
                raise InputValidationError("Paste a client request or upload at least one supported file.")
        else:
            try:
                payload = await request.json()
            except Exception as exc:  # noqa: BLE001
                raise InputValidationError("The request body must be JSON in the form {\"text\": \"...\"} or multipart form data.") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
                raise InputValidationError("The request body must include a text field.")
            text = payload["text"]
            process_input(text, settings)  # enforces min/max length
            extracted.append(("text", "Client request", text.strip(), None, {}))
    except TimeoutError as exc:
        raise AppError("Processing the uploaded file took too long. Try a smaller or simpler file.", status_code=422) from exc
    except AppError as exc:
        return _error_response(exc)

    total_chars = sum(len(body) for _, _, body, _, _ in extracted)
    if total_chars > settings.max_sources_total_chars:
        return _error_response(AppError(
            f"The combined sources exceed the {settings.max_sources_total_chars:,} character limit.",
            status_code=413, details={"max_chars": settings.max_sources_total_chars, "characters": total_chars},
        ))

    try:
        project = Project(title="New project", owner_key_hash=svc.hash_token(owner_key))
        db.add(project)
        db.flush()
        for kind, label, body, segments, meta in extracted:
            svc.create_source(db, project.id, kind=kind, label=label, text=body, segments=segments, meta=meta)
        analysis = svc.create_analysis(db, project, "initial")
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        return _error_response(_db_unavailable(exc))

    _runner(request).schedule(analysis.id)
    log_event("project_created", project_id=project.id, sources=len(extracted), analysis_id=analysis.id)

    db.expire_all()
    project = db.get(Project, project.id)
    if project is None:
        return _error_response(ProjectNotFoundError("Project not found."))
    state = svc.project_state(db, project)
    state["owner_key"] = owner_key
    return JSONResponse(content=state, headers={"Cache-Control": "no-store"})


@router.get("/projects")
def list_projects(
    db: Session = Depends(get_db),
    owner_key: str = Depends(require_owner_key),
):
    try:
        projects = svc.list_owned_projects(db, owner_key)
        return {"projects": [svc.project_summary(db, p) for p in projects]}
    except Exception as exc:  # noqa: BLE001
        return _error_response(_db_unavailable(exc))


@router.post("/projects/recover")
def recover_projects(
    request: Request,
    db: Session = Depends(get_db),
    owner_key: str = Depends(require_owner_key),
):
    """Validate a recovery code (sent as Bearer) and return the projects it owns."""
    projects = svc.list_owned_projects(db, owner_key)
    if not projects:
        return _error_response(ProjectNotFoundError("No project matches this recovery code."))
    return {"projects": [svc.project_summary(db, p) for p in projects]}


@router.get("/projects/{project_id}")
def get_project_state(
    request: Request,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
    owner_key: str = Depends(require_owner_key),
):
    try:
        return JSONResponse(content=svc.project_state(db, project), headers={"Cache-Control": "no-store"})
    except Exception as exc:  # noqa: BLE001
        return _error_response(_db_unavailable(exc))


@router.delete("/projects/{project_id}")
def delete_project(
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    try:
        project.deleted_at = utcnow()
        db.flush()
        db.delete(project)
        db.commit()
        log_event("project_deleted", project_id=project.id)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        return _error_response(_db_unavailable(exc))
    return {"deleted": True}


@router.post("/projects/{project_id}/owner-key/rotate")
def rotate_key(
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    new_key = svc.rotate_owner_key(db, project)
    db.commit()
    return {"owner_key": new_key}


@router.post("/projects/{project_id}/sources")
async def add_source(
    request: Request,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    settings = _settings(request)
    enforce_rate_limit(request, "upload", limit=settings.upload_rate_limit_per_minute)
    content_type = (request.headers.get("content-type") or "").lower()
    try:
        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            existing = svc.active_sources(db, project.id)
            files = [f for f in form.getlist("files") if hasattr(f, "read")]
            text_value = form.get("text")
            pasted = text_value.strip() if isinstance(text_value, str) and text_value.strip() else ""
            new_count = len(files) + (1 if pasted else 0)
            if new_count == 0:
                raise InputValidationError("Provide text or upload at least one supported file.")
            if len(existing) + new_count > settings.max_files_per_project + 1:
                raise TooManyFilesError(
                    f"A project can hold at most {settings.max_files_per_project + 1} sources (original request + uploads).",
                    details={"max_files": settings.max_files_per_project},
                )
            total_existing = sum(s.char_count for s in existing)
            ocr = _app_services(request).get("ocr")
            added: list[Source] = []
            if pasted:
                if len(pasted) < 20:
                    raise InputValidationError("Add at least 20 characters of text to analyse.")
                if total_existing + len(pasted) > settings.max_sources_total_chars:
                    raise AppError(
                        f"The combined sources would exceed the {settings.max_sources_total_chars:,} character limit.",
                        status_code=413,
                    )
                extracted = extract_plain_text(pasted, f"Pasted text {len(existing) + 1}", settings)
                added.append(svc.create_source(db, project.id, kind="text", label=extracted.label, text=extracted.text, segments=extracted.segments, meta=extracted.meta))
                total_existing += len(pasted)
            for f in files:
                data = await f.read(settings.max_upload_bytes + 1)
                source = await asyncio.wait_for(
                    asyncio.to_thread(extract_from_upload, f.filename, f.content_type, data, settings, ocr),
                    timeout=settings.processing_timeout_seconds + settings.gemini_timeout_seconds,
                )
                if total_existing + len(source.text) > settings.max_sources_total_chars:
                    raise AppError(
                        f"The combined sources would exceed the {settings.max_sources_total_chars:,} character limit.",
                        status_code=413,
                    )
                total_existing += len(source.text)
                added.append(svc.create_source(db, project.id, kind=source.kind, label=source.label, text=source.text, segments=source.segments, meta=source.meta))
            project.version += 1
            project.updated_at = utcnow()
            svc.append_event(db, project.id, "project_updated", {"sources_added": [s.id for s in added]})
            db.commit()
            return {"sources": [svc.serialize_source(s) for s in added]}
        payload = await request.json()
        text = payload.get("text") if isinstance(payload, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise InputValidationError("The body must include a text field.")
        extracted = extract_plain_text(text, "Pasted text", settings)
        src = svc.create_source(db, project.id, kind="text", label=extracted.label, text=extracted.text, segments=extracted.segments, meta=extracted.meta)
        db.commit()
        return {"sources": [svc.serialize_source(src)]}
    except TimeoutError:
        db.rollback()
        return _error_response(AppError("Processing the uploaded file took too long. Try a smaller or simpler file.", status_code=422))
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        return _error_response(_db_unavailable(exc))


@router.delete("/projects/{project_id}/sources/{source_id}")
def remove_source(
    source_id: str,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    src = db.get(Source, source_id)
    if src is None or src.project_id != project.id:
        return _error_response(ProjectNotFoundError("Source not found."))
    src.status = "removed"
    src.removed_at = utcnow()
    project.version += 1
    project.updated_at = utcnow()
    svc.append_event(db, project.id, "project_updated", {"source_removed": src.id})
    db.commit()
    return {"removed": True}


@router.post("/projects/{project_id}/analyses", status_code=202)
async def start_analysis(
    request: Request,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    if not svc.active_sources(db, project.id):
        return _error_response(InputValidationError("Add at least one source before analysing."))
    running = db.scalar(select(Analysis).where(Analysis.project_id == project.id, Analysis.status == "running"))
    queued = db.scalar(select(Analysis).where(Analysis.project_id == project.id, Analysis.status == "queued"))
    if running is not None or queued is not None:
        existing = running or queued
        return JSONResponse(status_code=202, content={"analysis_id": existing.id, "status": existing.status, "coalesced": True})
    analysis = svc.create_analysis(db, project, "manual_reanalysis")
    db.commit()
    _runner(request).schedule(analysis.id)
    log_event("analysis_requested", project_id=project.id, analysis_id=analysis.id)
    return {"analysis_id": analysis.id, "status": "queued"}


# --------------------------------------------------------------------------- rounds & share tokens

@router.post("/projects/{project_id}/rounds")
async def create_round(
    request: Request,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    settings = _settings(request)
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return _error_response(InputValidationError("The request body must be JSON."))
    if not isinstance(payload, dict):
        return _error_response(InputValidationError("The request body must be a JSON object."))
    question_ids = payload.get("question_ids") or []
    if not isinstance(question_ids, list) or not all(isinstance(q, str) for q in question_ids):
        return _error_response(InputValidationError("question_ids must be a list of question ids."))
    expires = payload.get("expires_in_days")
    if expires is not None and (not isinstance(expires, int) or isinstance(expires, bool) or expires < 1):
        return _error_response(InputValidationError("expires_in_days must be a positive whole number."))
    context_message = payload.get("context_message") or ""
    if not isinstance(context_message, str):
        return _error_response(InputValidationError("context_message must be text."))
    try:
        round_obj, token, raw_token = svc.create_round(
            db, project, settings, question_ids, expires_in_days=expires, context_message=context_message,
        )
        db.commit()
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    base = settings.public_base_url.strip().rstrip("/") or str(request.base_url).rstrip("/")
    share_url = f"{base}/c/{raw_token}"
    data = svc.serialize_round(db, round_obj, include_token=token)
    data["share_url"] = share_url
    data["share_path"] = f"/c/{raw_token}"
    data["token"] = raw_token
    log_event("clarification_round_created", project_id=project.id, round_id=round_obj.id, questions=len(question_ids))
    return JSONResponse(status_code=201, content=data, headers={"Cache-Control": "no-store"})


@router.get("/projects/{project_id}/rounds")
def list_rounds(project: Project = Depends(get_project), db: Session = Depends(get_db)):
    rounds = list(db.scalars(select(ClarificationRound).where(ClarificationRound.project_id == project.id).order_by(ClarificationRound.round_number)))
    return {"rounds": [svc.serialize_round(db, r) for r in rounds]}


@router.get("/projects/{project_id}/rounds/{round_id}")
def get_round(round_id: str, project: Project = Depends(get_project), db: Session = Depends(get_db)):
    rnd = db.get(ClarificationRound, round_id)
    if rnd is None or rnd.project_id != project.id:
        return _error_response(ProjectNotFoundError("Round not found."))
    return svc.serialize_round(db, rnd)


@router.post("/projects/{project_id}/rounds/{round_id}/close")
async def close_round(round_id: str, project: Project = Depends(get_project), db: Session = Depends(get_db)):
    rnd = db.get(ClarificationRound, round_id)
    if rnd is None or rnd.project_id != project.id:
        return _error_response(ProjectNotFoundError("Round not found."))
    svc.close_round(db, project, rnd, status="closed")
    db.commit()
    return svc.serialize_round(db, rnd)


@router.delete("/projects/{project_id}/share-tokens/{token_id}")
def revoke_token(token_id: str, project: Project = Depends(get_project), db: Session = Depends(get_db)):
    try:
        token = svc.revoke_share_token(db, project, token_id)
        db.commit()
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    return svc.serialize_share_token(token)


@router.post("/projects/{project_id}/share-tokens/{token_id}/rotate")
def rotate_token(token_id: str, request: Request, project: Project = Depends(get_project), db: Session = Depends(get_db)):
    settings = _settings(request)
    try:
        token, raw = svc.rotate_share_token(db, project, token_id, settings)
        db.commit()
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    base = settings.public_base_url.strip().rstrip("/") or str(request.base_url).rstrip("/")
    data = svc.serialize_share_token(token)
    data["share_url"] = f"{base}/c/{raw}"
    data["share_path"] = f"/c/{raw}"
    return JSONResponse(status_code=201, content=data, headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------- brief versions

@router.get("/projects/{project_id}/briefs")
def list_briefs(project: Project = Depends(get_project), db: Session = Depends(get_db)):
    versions = list(db.scalars(select(BriefVersion).where(BriefVersion.project_id == project.id).order_by(BriefVersion.version_number.desc())))
    return {"versions": [svc.serialize_brief_version(v) for v in versions]}


@router.get("/projects/{project_id}/briefs/{version_id}")
def get_brief(version_id: str, project: Project = Depends(get_project), db: Session = Depends(get_db)):
    version = db.get(BriefVersion, version_id)
    if version is None or version.project_id != project.id:
        return _error_response(ProjectNotFoundError("Brief version not found."))
    return svc.serialize_brief_version(version, include_markdown=True)


@router.patch("/projects/{project_id}/brief")
async def save_brief(
    request: Request,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return _error_response(InputValidationError("The request body must be JSON."))
    if not isinstance(payload, dict):
        return _error_response(InputValidationError("The request body must be a JSON object."))
    base_version_id = payload.get("base_version_id")
    title = payload.get("title")
    markdown = payload.get("markdown")
    if not isinstance(base_version_id, str) or not isinstance(title, str) or not isinstance(markdown, str):
        return _error_response(InputValidationError("base_version_id, title and markdown are required text fields."))
    if len(markdown) > 200_000:
        return _error_response(AppError("The brief is too large to save.", status_code=413))
    try:
        version = svc.save_manual_brief(db, project, base_version_id, title.strip()[:255] or "Untitled brief", markdown)
        db.commit()
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    return svc.serialize_brief_version(version, include_markdown=True)


@router.post("/projects/{project_id}/briefs/{version_id}/apply")
def apply_brief(version_id: str, project: Project = Depends(get_project), db: Session = Depends(get_db)):
    try:
        version = svc.apply_brief_version(db, project, version_id)
        db.commit()
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    return svc.serialize_brief_version(version, include_markdown=True)


# --------------------------------------------------------------------------- SSE events

@router.get("/projects/{project_id}/events")
async def project_events(
    request: Request,
    project: Project = Depends(get_project),
    db: Session = Depends(get_db),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: int = Query(default=0),
    once: bool = Query(default=False),
):
    settings = _settings(request)
    cursor = max(after, _to_int(last_event_id))
    project_id = project.id
    return StreamingResponse(
        _event_stream(request, project_id, cursor, settings, once=once),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _to_int(value: str | None) -> int:
    try:
        return int(str(value).strip()) if value is not None else 0
    except (TypeError, ValueError):
        return 0


async def _event_stream(request: Request, project_id: str, cursor: int, settings: Settings, once: bool = False) -> AsyncGenerator[str, None]:
    from app.models import Event

    factory = request.app.state.session_factory
    poll = max(50, settings.event_poll_ms) / 1000.0
    started = time.monotonic()
    max_duration = 25 * 60.0
    last_heartbeat = time.monotonic()
    yield ": connected\n\n"
    try:
        while True:
            if await request.is_disconnected():
                break
            now = time.monotonic()
            if now - started >= max_duration:
                yield "event: reconnect\ndata: {\"reason\":\"max_duration\"}\n\n"
                break

            def poll_once(cursor_value: int) -> tuple[list[Event], int, bool, int]:
                with factory() as db:
                    rows = list(db.scalars(
                        select(Event).where(Event.project_id == project_id, Event.id > cursor_value).order_by(Event.id).limit(100)
                    ))
                    oldest = db.scalar(select(Event.id).where(Event.project_id == project_id).order_by(Event.id.asc()).limit(1))
                    latest = db.scalar(select(Event.id).where(Event.project_id == project_id).order_by(Event.id.desc()).limit(1)) or 0
                    resync = cursor_value > 0 and oldest is not None and cursor_value < int(oldest) - 1
                    return rows, int(oldest or 0), resync, int(latest)

            rows, _oldest, resync, latest = await asyncio.to_thread(poll_once, cursor)
            if resync:
                yield f"id: {latest}\nevent: sync_required\ndata: {json.dumps({'type': 'sync_required', 'latest_id': latest})}\n\n"
                cursor = latest
            for ev in rows:
                data = json.dumps(svc.serialize_event(ev))
                yield f"id: {ev.id}\nevent: {ev.type}\ndata: {data}\n\n"
                cursor = ev.id
            if once:
                break
            if time.monotonic() - last_heartbeat >= 15:
                yield ": ping\n\n"
                last_heartbeat = time.monotonic()
            await asyncio.sleep(poll)
    except asyncio.CancelledError:  # pragma: no cover - client disconnect
        return


# =========================================================================== public client routes

client_router = APIRouter(tags=["client"])


def _resolve_token(request: Request, db: Session, token: str, coalesce: bool = False):
    settings = _settings(request)
    enforce_rate_limit(request, "client_read", limit=settings.client_rate_limit_per_minute)
    enforce_rate_limit(request, "client_token", limit=settings.client_rate_limit_per_minute)
    tok, round_obj, project = svc.validate_share_token(db, token)
    tok.use_count += 1
    tok.last_accessed_at = utcnow()
    db.commit()
    return settings, tok, round_obj, project


@client_router.get("/client/{token}")
def client_round(token: str, request: Request, db: Session = Depends(get_db)):
    try:
        _settings_obj, tok, round_obj, project = _resolve_token(request, db, token)
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        return _error_response(_db_unavailable(exc))
    return JSONResponse(content=svc.client_round_view(db, tok, round_obj, project), headers={"Cache-Control": "no-store"})


@client_router.post("/client/{token}/answers")
async def client_submit_answers(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    try:
        settings, tok, round_obj, project = _resolve_token(request, db, token)
        enforce_rate_limit(request, "client_submit", limit=settings.client_submit_rate_limit_per_minute)
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return _error_response(InputValidationError("The request body must be JSON."))
    if not isinstance(payload, dict) or not isinstance(payload.get("answers"), list):
        return _error_response(InputValidationError("Provide answers as a list of {question_id, answer_text}."))
    try:
        response, analysis, created = svc.submit_answers(db, project, round_obj, payload["answers"], idempotency_key, settings)
        db.commit()
    except AppError as exc:
        db.rollback()
        return _error_response(exc)
    except IntegrityError as exc:
        # Concurrent duplicate submission with the same idempotency key: the other request won
        # the unique constraint. Resolve against the persisted submission instead of failing.
        db.rollback()
        raced = svc.resolve_idempotent_submission(db, round_obj, payload["answers"], idempotency_key, settings)
        if raced is None:
            log_event("database_error", error=type(exc).__name__, detail=_error_detail(exc))
            return _error_response(_db_unavailable(exc))
        response, created = raced
        analysis = None
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        return _error_response(_db_unavailable(exc))
    if created and analysis is not None:
        _runner(request).schedule(analysis.id)
        log_event("client_answers_received", project_id=project.id, round_id=round_obj.id, answers=len(response.get("accepted_question_ids", [])))
    view = svc.client_round_view(db, tok, round_obj, project)
    return JSONResponse(status_code=202 if created else 200, content={"submission": response, "round": view, "created": created})


# --------------------------------------------------------------------------- misc

@router.get("/projects/{project_id}/changes")
def project_changes(project: Project = Depends(get_project), db: Session = Depends(get_db)):
    """What changed between the two latest completed analyses (added/removed/changed requirements)."""
    completed = list(db.scalars(
        select(Analysis).where(Analysis.project_id == project.id, Analysis.status == "completed").order_by(Analysis.version_number.desc()).limit(2)
    ))
    if len(completed) < 2:
        return {"from_version": None, "to_version": completed[0].version_number if completed else None, "added": [], "removed": [], "changed": []}
    newest, older = completed[0], completed[1]
    old = older.result or {}
    new = newest.result or {}

    def requirements(res: dict) -> list[dict]:
        return list(res.get("confirmed_requirements", [])) + list(res.get("unclear_requirements", []))

    def _norm(text: str) -> str:
        return " ".join((text or "").lower().split()).strip(" .,;:!?")

    def _same_requirement(a: dict, b: dict) -> bool:
        """Same logical requirement across analyses: same evidence key, or the model quoted the same
        text (possibly a slightly different span) for a reworded title."""
        if a.get("stable_key") and a.get("stable_key") == b.get("stable_key"):
            return True
        qa, qb = _norm(a.get("source_quote", "")), _norm(b.get("source_quote", ""))
        if qa and qb and (qa in qb or qb in qa):
            return True
        # Overlapping evidence spans in the same source (e.g. a longer/shorter quote).
        for ea in a.get("evidence", []) or []:
            for eb in b.get("evidence", []) or []:
                if (ea.get("source_id") or "") != (eb.get("source_id") or ""):
                    continue
                start, end = max(ea.get("start", 0), eb.get("start", 0)), min(ea.get("end", 0), eb.get("end", 0))
                shorter = max(1, min(ea.get("end", 0) - ea.get("start", 0), eb.get("end", 0) - eb.get("start", 0)))
                if end > start and (end - start) / shorter >= 0.6:
                    return True
        return False

    old_reqs, new_reqs = requirements(old), requirements(new)
    matched_old: set[int] = set()
    added: list[dict] = []
    changed: list[dict] = []
    for nr in new_reqs:
        match_idx = next((i for i, orq in enumerate(old_reqs) if i not in matched_old and _same_requirement(orq, nr)), None)
        if match_idx is None:
            added.append({"title": nr.get("title"), "classification": nr.get("final_classification"), "source_quote": nr.get("source_quote", "")})
            continue
        matched_old.add(match_idx)
        orq = old_reqs[match_idx]
        if orq.get("final_classification") != nr.get("final_classification"):
            changed.append({
                "title": nr.get("title"),
                "from": orq.get("final_classification"),
                "to": nr.get("final_classification"),
                "source_quote": nr.get("source_quote", ""),
            })
    removed = [
        {"title": orq.get("title"), "classification": orq.get("final_classification"), "source_quote": orq.get("source_quote", "")}
        for i, orq in enumerate(old_reqs) if i not in matched_old
    ]
    return {
        "from_version": older.version_number,
        "to_version": newest.version_number,
        "added": added,
        "removed": removed,
        "changed": changed,
        "new_contradictions": len(new.get("contradictions", [])) - len(old.get("contradictions", [])),
    }
