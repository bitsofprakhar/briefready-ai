"""BriefReady AI backend entrypoint.

Single FastAPI service that serves the API and (optionally) the built React SPA.
Round 2's stateless /api/analyze endpoint is preserved; Round 3 adds persistent projects,
clarification rounds/links, semantic verification and multimodal sources.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, get_settings
from app.db import make_engine, make_session_factory
from app.routes import analyze, health, projects
from app.schemas.analysis import ErrorDetail
from app.services.ai_extractor import AIExtractor
from app.services.document_processor import GeminiOCR
from app.services.job_runner import AnalysisJobRunner
from app.services.semantic_engine import SemanticVerifier
from app.utils.errors import AppError
from app.utils.logging import log_event
from app.utils.rate_limit import SlidingWindowRateLimiter

# Content-Security-Policy for the SPA shell. The app loads Google Fonts and uses inline style
# attributes (React/Tailwind), but never executes third-party or inline scripts.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def create_app(
    settings: Settings | None = None,
    extractor: AIExtractor | None = None,
    semantic_verifier: SemanticVerifier | None = None,
    ocr: GeminiOCR | None = None,
    inline_jobs: bool = False,
) -> FastAPI:
    settings = settings or get_settings()

    engine = make_engine(settings)
    session_factory = make_session_factory(engine)
    try:
        from app.db import init_db

        init_db(engine)
    except Exception as exc:  # noqa: BLE001
        # Do not crash the process at import/startup if the database is waking up; the health
        # endpoint reports db_ok=false and DB routes return a structured 503.
        log_event("db_init_failed", error=type(exc).__name__)

    extractor = extractor or AIExtractor(settings)
    semantic_verifier = semantic_verifier or SemanticVerifier(settings)
    ocr_provider = ocr if ocr is not None else (GeminiOCR(settings) if settings.ocr_enabled else None)
    job_runner = AnalysisJobRunner(session_factory, settings, extractor, semantic_verifier, inline=inline_jobs)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log_event(
            "service_start",
            model=settings.gemini_model,
            ai_configured=bool(settings.gemini_api_key.strip()),
            env=settings.app_env,
            persistence=not settings.is_sqlite or settings.database_url,
        )
        try:
            job_runner.recover_on_startup()
        except Exception as exc:  # noqa: BLE001
            log_event("job_recovery_failed", error=type(exc).__name__)
        yield

    app = FastAPI(
        title="BriefReady AI API",
        description="Convert unstructured client requests into evidence-backed project briefs. AI proposes; code verifies.",
        version=health.APP_VERSION,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.extractor = extractor
    app.state.semantic_verifier = semantic_verifier
    app.state.job_runner = job_runner
    app.state.services = {"ocr": ocr_provider}
    app.state.rate_limiter = SlidingWindowRateLimiter(settings.rate_limit_per_minute)
    app.state.client_rate_limiter = SlidingWindowRateLimiter(max(settings.client_rate_limit_per_minute, settings.client_submit_rate_limit_per_minute, settings.upload_rate_limit_per_minute))

    # Restricted CORS: only configured origins (same-origin via Caddy/Railway needs none).
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Accept", "Authorization", "Idempotency-Key", "Last-Event-ID"],
            expose_headers=["X-Request-Id", "Retry-After"],
            max_age=600,
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/") or request.url.path.startswith("/c/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):  # type: ignore[no-untyped-def]
        # Never echo the submitted body in the error response.
        fields = [".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()]
        detail = ErrorDetail(
            code="invalid_input",
            message="The request body is missing required fields or has an invalid format.",
            retryable=False,
            details={"fields": fields},
        )
        return JSONResponse(status_code=422, content={"error": detail.model_dump()})

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):  # type: ignore[no-untyped-def]
        detail = ErrorDetail(code=exc.code, message=exc.message, retryable=exc.retryable, details=exc.details)
        headers: dict[str, str] = {}
        retry_after = exc.details.get("retry_after")
        if isinstance(retry_after, int):
            headers["Retry-After"] = str(retry_after)
        return JSONResponse(status_code=exc.status_code, content={"error": detail.model_dump()}, headers=headers)

    @app.exception_handler(SQLAlchemyError)
    async def db_error_handler(request: Request, exc: SQLAlchemyError):  # type: ignore[no-untyped-def]
        orig = getattr(exc, "orig", None)
        detail_text = str(orig).splitlines()[0][:240] if orig is not None else ""
        log_event("database_error", error=type(exc).__name__, path=request.url.path, detail=detail_text)
        detail = ErrorDetail(
            code="database_unavailable",
            message="The project database is temporarily unavailable. Please retry.",
            retryable=True,
        )
        return JSONResponse(status_code=503, content={"error": detail.model_dump()})

    @app.exception_handler(404)
    async def not_found(request: Request, exc):  # type: ignore[no-untyped-def]
        detail = ErrorDetail(code="not_found", message="The requested endpoint does not exist.", retryable=False)
        return JSONResponse(status_code=404, content={"error": detail.model_dump()})

    app.include_router(health.router, prefix="/api")
    app.include_router(analyze.router, prefix="/api")
    app.include_router(projects.router, prefix="/api")
    app.include_router(projects.client_router, prefix="/api")

    _mount_frontend(app, settings)
    return app


def _mount_frontend(app: FastAPI, settings: Settings) -> None:
    """Serve the built React SPA from the same origin when FRONTEND_DIST_DIR is set."""
    dist = Path(settings.frontend_dist_dir).resolve() if settings.frontend_dist_dir else None
    index_file = dist / "index.html" if dist else None
    if not dist or not index_file or not index_file.is_file():
        return

    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        # Hashed build assets are immutable (same policy as the Caddyfile).
        class _AssetFiles(StaticFiles):
            def file_response(self, *args, **kwargs):  # type: ignore[no-untyped-def]
                response = super().file_response(*args, **kwargs)
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                return response

        app.mount("/assets", _AssetFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):  # type: ignore[no-untyped-def]
        # API paths keep the structured JSON 404 (never the SPA shell).
        if full_path == "api" or full_path.startswith("api/"):
            detail = ErrorDetail(code="not_found", message="The requested endpoint does not exist.", retryable=False)
            return JSONResponse(status_code=404, content={"error": detail.model_dump()})
        # Real files inside dist (e.g. favicon.svg) are served directly.
        if full_path:
            candidate = (dist / full_path).resolve()
            if candidate.is_file() and dist in candidate.parents:
                return FileResponse(candidate)
        # Everything else is a client-side route (including /projects/:id and /c/:token).
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})


app = create_app()
