"""Health endpoint: GET /api/health (+ readiness)."""
from __future__ import annotations

from fastapi import APIRouter, Request

from app.db import ping_db
from app.schemas.analysis import HealthResponse

router = APIRouter(tags=["system"])
APP_VERSION = "3.0.0"


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    extractor = getattr(request.app.state, "extractor", None)
    configured = extractor.is_configured() if extractor is not None else bool(settings.gemini_api_key.strip())
    engine = getattr(request.app.state, "engine", None)
    db_ok = ping_db(engine) if engine is not None else False
    return HealthResponse(
        status="ok" if configured and db_ok else "degraded",
        version=APP_VERSION,
        ai_configured=configured,
        model=settings.gemini_model,
        max_input_chars=settings.max_input_chars,
        rate_limit_per_minute=settings.rate_limit_per_minute,
        persistence_configured=True,
        db_ok=db_ok,
        semantic_enabled=bool(settings.semantic_verification_enabled),
        ocr_enabled=bool(settings.ocr_enabled),
    )
