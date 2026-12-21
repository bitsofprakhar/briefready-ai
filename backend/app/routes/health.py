"""Health endpoint: GET /api/health"""
from __future__ import annotations

from fastapi import APIRouter, Request

from app.config import get_settings
from app.schemas.analysis import HealthResponse

router = APIRouter(tags=["system"])
APP_VERSION = "2.0.0"


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    settings = get_settings()
    extractor = getattr(request.app.state, "extractor", None)
    configured = extractor.is_configured() if extractor is not None else bool(settings.gemini_api_key.strip())
    return HealthResponse(
        status="ok" if configured else "degraded",
        version=APP_VERSION,
        ai_configured=configured,
        model=settings.gemini_model,
        max_input_chars=settings.max_input_chars,
        rate_limit_per_minute=settings.rate_limit_per_minute,
    )
