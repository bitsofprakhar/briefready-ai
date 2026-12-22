"""BriefReady AI backend entrypoint.

Stateless FastAPI service. No database, no authentication, no permanent request storage.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, get_settings
from app.routes import analyze, health
from app.schemas.analysis import ErrorDetail
from app.services.ai_extractor import AIExtractor
from app.utils.logging import log_event
from app.utils.rate_limit import SlidingWindowRateLimiter


def create_app(settings: Settings | None = None, extractor: AIExtractor | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log_event(
            "service_start",
            model=settings.gemini_model,
            ai_configured=bool(settings.gemini_api_key.strip()),
            env=settings.app_env,
        )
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
    app.state.extractor = extractor or AIExtractor(settings)
    app.state.rate_limiter = SlidingWindowRateLimiter(settings.rate_limit_per_minute)

    # Restricted CORS: only configured origins (same-origin via Caddy needs none).
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type", "Accept"],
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
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):  # type: ignore[no-untyped-def]
        # Never echo the submitted body in the error response.
        fields = [".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()]
        detail = ErrorDetail(
            code="invalid_input",
            message="The request body must be JSON in the form {\"text\": \"...\"}.",
            retryable=False,
            details={"fields": fields},
        )
        return JSONResponse(status_code=422, content={"error": detail.model_dump()})

    @app.exception_handler(404)
    async def not_found(request: Request, exc):  # type: ignore[no-untyped-def]
        detail = ErrorDetail(code="not_found", message="The requested endpoint does not exist.", retryable=False)
        return JSONResponse(status_code=404, content={"error": detail.model_dump()})

    app.include_router(health.router, prefix="/api")
    app.include_router(analyze.router, prefix="/api")

    _mount_frontend(app, settings)
    return app


def _mount_frontend(app: FastAPI, settings: Settings) -> None:
    """Serve the built React SPA from the same origin when FRONTEND_DIST_DIR is set.

    Used by the single-service Railway deployment (one container serves both the SPA and
    /api). When the directory is absent (local dev, Caddy compose stack) nothing is mounted
    and the app behaves exactly as before.
    """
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
        # Everything else is a client-side route: return the SPA shell.
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})


app = create_app()
