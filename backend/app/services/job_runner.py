"""Database-tracked background analysis jobs.

Jobs are rows in `analyses` (queued → running → completed/failed/interrupted). A project has
at most one running job; queued jobs are coalesced so the latest snapshot wins. A restart or
Railway sleep marks stale running jobs as interrupted and resumes queued ones.

When `inline` is True (tests / explicit sync mode) the job runs synchronously right after the
request commits, so API clients immediately observe the completed state. Production schedules
an asyncio task on the event loop.
"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import defaultdict

from sqlalchemy import select, update

from app.config import Settings
from app.models import Analysis, Project, utcnow
from app.schemas.analysis import StageReport
from app.services import project_service
from app.services.ai_extractor import AIExtractor
from app.services.pipeline import run_analysis_sources
from app.services.semantic_engine import SemanticVerifier
from app.utils.errors import AppError
from app.utils.logging import log_event


class AnalysisJobRunner:
    def __init__(self, session_factory, settings: Settings, extractor: AIExtractor | None = None, semantic_verifier: SemanticVerifier | None = None, inline: bool = False):
        self.session_factory = session_factory
        self.settings = settings
        self.extractor = extractor or AIExtractor(settings)
        self.semantic_verifier = semantic_verifier or SemanticVerifier(settings)
        self.inline = inline
        self._tasks: set[asyncio.Task] = set()
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._thread_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    # ------------------------------------------------------------------ scheduling

    def schedule(self, analysis_id: str) -> None:
        if self.inline:
            self.run_inline(analysis_id)
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.run_inline(analysis_id)
            return
        task = loop.create_task(self.run_project_jobs_for(analysis_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def run_inline(self, analysis_id: str) -> None:
        """Execute queued jobs synchronously (tests and environments without an event loop).

        Safe to call from an async request handler: when an event loop is already running the
        work executes in a worker thread with its own loop, serialized per project.
        """
        with self.session_factory() as db:
            analysis = db.get(Analysis, analysis_id)
            if analysis is None:
                return
            project_id = analysis.project_id
        lock = self._thread_locks[project_id]

        def work() -> None:
            with lock:
                asyncio.run(self._run_chain(project_id, analysis_id))

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            work()
            return
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="briefready-job") as pool:
            pool.submit(work).result()

    async def run_project_jobs_for(self, analysis_id: str) -> None:
        with self.session_factory() as db:
            analysis = db.get(Analysis, analysis_id)
            if analysis is None:
                return
            project_id = analysis.project_id
        async with self._locks[project_id]:
            await self._run_chain(project_id, analysis_id)

    async def _run_chain(self, project_id: str, first_analysis_id: str) -> None:
        # Run the requested job, then any jobs queued while it was running (latest snapshot wins).
        queue = [first_analysis_id]
        seen: set[str] = set()
        while queue:
            next_id = queue.pop(0)
            if next_id in seen:
                continue
            seen.add(next_id)
            await self._run_one(next_id)
            with self.session_factory() as db:
                pending = list(db.scalars(
                    select(Analysis.id).where(Analysis.project_id == project_id, Analysis.status == "queued").order_by(Analysis.version_number)
                ))
            queue.extend(pending)

    # ------------------------------------------------------------------ execution

    async def _run_one(self, analysis_id: str) -> None:
        with self.session_factory() as db:
            claimed = db.execute(
                update(Analysis).where(Analysis.id == analysis_id, Analysis.status == "queued")
                .values(status="running", job_claimed_at=utcnow(), started_at=utcnow())
            )
            db.commit()
            if claimed.rowcount != 1:
                return
            analysis = db.get(Analysis, analysis_id)
            if analysis is None:
                return
            project = db.get(Project, analysis.project_id)
            if project is None or project.deleted_at is not None:
                analysis.status = "failed"
                analysis.error_code = "project_deleted"
                analysis.error_message = "The project was deleted."
                db.commit()
                return
            project_id = project.id
            version_number = analysis.version_number
            request_id = f"v{version_number}-{analysis.id[:8]}"
            try:
                processed_sources = project_service.build_processed_sources(db, project_id, self.settings)
            except AppError as exc:
                project_service.mark_analysis_failed(db, analysis, exc.code, exc.message)
                project_service.append_event(db, project_id, "analysis_failed", {
                    "analysis_id": analysis.id, "code": exc.code, "message": exc.message,
                })
                db.commit()
                return
            resolved_statements = project_service.resolved_statements_for_project(db, project_id)
            resolved_identities = project_service.resolved_question_identities(db, project_id)
            db.commit()

        if not processed_sources:
            with self.session_factory() as db:
                analysis = db.get(Analysis, analysis_id)
                if analysis is not None:
                    project_service.mark_analysis_failed(db, analysis, "no_sources", "No active sources to analyse.")
                    project_service.append_event(db, project_id, "analysis_failed", {"analysis_id": analysis_id, "code": "no_sources", "message": "No active sources to analyse."})
                    db.commit()
            return

        started = time.perf_counter()

        def on_stage(report: StageReport) -> None:
            # Persist each real stage completion as an event for live progress.
            with self.session_factory() as db:
                project_service.append_event(db, project_id, "stage_completed", {
                    "analysis_id": analysis_id,
                    "stage": report.model_dump(mode="json"),
                })
                db.commit()

        try:
            result = await run_analysis_sources(
                processed_sources,
                self.settings,
                extractor=self.extractor,
                on_stage=on_stage,
                semantic_verifier=self.semantic_verifier,
                request_id=request_id,
                analysis_version=version_number,
                resolved_statements=resolved_statements,
                resolved_question_identities=resolved_identities,
            )
        except AppError as exc:
            with self.session_factory() as db:
                analysis = db.get(Analysis, analysis_id)
                if analysis is not None and analysis.status == "running":
                    project_service.mark_analysis_failed(db, analysis, exc.code, exc.message)
                    project_service.append_event(db, project_id, "analysis_failed", {
                        "analysis_id": analysis_id, "code": exc.code, "message": exc.message, "retryable": exc.retryable,
                    })
                    db.commit()
            log_event("analysis_job_failed", analysis_id=analysis_id, code=exc.code)
            return
        except Exception as exc:  # noqa: BLE001
            with self.session_factory() as db:
                analysis = db.get(Analysis, analysis_id)
                if analysis is not None and analysis.status == "running":
                    project_service.mark_analysis_failed(db, analysis, "internal_error", "The analysis failed unexpectedly. Please retry.")
                    project_service.append_event(db, project_id, "analysis_failed", {
                        "analysis_id": analysis_id, "code": "internal_error", "message": "The analysis failed unexpectedly. Please retry.", "retryable": True,
                    })
                    db.commit()
            log_event("analysis_job_failed", analysis_id=analysis_id, code="internal_error", error=type(exc).__name__)
            return

        with self.session_factory() as db:
            analysis = db.get(Analysis, analysis_id)
            project = db.get(Project, project_id)
            if analysis is None or project is None or project.deleted_at is not None or analysis.status != "running":
                return
            try:
                questions, brief = project_service.persist_analysis_result(db, project, analysis, result)
                resolved_count = project_service.evaluate_round_resolutions(db, project, analysis, result)
                project_service.append_event(db, project_id, "questions_updated", {
                    "analysis_id": analysis_id,
                    "question_count": len(questions),
                    "resolved_count": resolved_count,
                })
                project_service.append_event(db, project_id, "analysis_completed", {
                    "analysis_id": analysis_id,
                    "version": version_number,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    "confirmed": len(result.confirmed_requirements),
                    "unclear": len(result.unclear_requirements),
                    "questions": len(result.questions),
                    "contradictions": len(result.contradictions),
                    "missing_decisions": len(result.missing_decisions),
                    "brief_version": brief.version_number if brief is not None else None,
                    "brief_status": brief.status if brief is not None else "",
                })
                db.commit()
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                analysis = db.get(Analysis, analysis_id)
                if analysis is not None:
                    project_service.mark_analysis_failed(db, analysis, "persistence_error", "The analysis result could not be saved. Please retry.")
                    project_service.append_event(db, project_id, "analysis_failed", {
                        "analysis_id": analysis_id, "code": "persistence_error", "message": "The analysis result could not be saved. Please retry.",
                    })
                    db.commit()
                log_event("analysis_persist_failed", analysis_id=analysis_id, error=type(exc).__name__)
            else:
                log_event("analysis_job_complete", analysis_id=analysis_id, ms=round((time.perf_counter() - started) * 1000, 1))

    # ------------------------------------------------------------------ startup recovery

    def recover_on_startup(self) -> None:
        """Mark stale running jobs interrupted and re-queue queued ones after a restart/sleep."""
        with self.session_factory() as db:
            stale = list(db.scalars(select(Analysis).where(Analysis.status == "running")))
            for analysis in stale:
                analysis.status = "interrupted"
                analysis.error_code = "interrupted"
                analysis.error_message = "The analysis was interrupted by a service restart or sleep. Please retry."
                analysis.completed_at = utcnow()
                project_service.append_event(db, analysis.project_id, "analysis_failed", {
                    "analysis_id": analysis.id, "code": "interrupted",
                    "message": analysis.error_message, "retryable": True,
                })
            queued = list(db.scalars(select(Analysis.id).where(Analysis.status == "queued").order_by(Analysis.version_number)))
            db.commit()
        for analysis_id in queued:
            self.schedule(analysis_id)
