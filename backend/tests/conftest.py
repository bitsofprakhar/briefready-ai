"""Shared pytest fixtures and a controllable fake extractor for deterministic tests.

The FakeExtractor returns pre-built ExtractionResult fixtures (or raises configured
errors). It lets us test validation, intelligence, question generation, brief
generation and API behaviour without calling Gemini. Real-AI behaviour is tested
separately via tests/test_live_gemini.py (skipped unless GEMINI_API_KEY is set).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from app.config import Settings
from app.schemas.extraction import (
    ExtractionResult,
    RawBudget,
    RawDeliverable,
    RawProject,
    RawRequirement,
    RawTimeline,
)
from app.services.ai_extractor import AIExtractor


class FakeExtractor(AIExtractor):
    """Returns a fixed ExtractionResult (or a per-call callable result)."""

    def __init__(self, settings: Settings, result: ExtractionResult | Callable[[Any], ExtractionResult] | Exception):
        super().__init__(settings)
        self._result = result
        self.calls = 0
        self.last_sources: list[Any] = []

    def is_configured(self) -> bool:
        return True

    async def extract(self, processed):  # type: ignore[override]
        self.calls += 1
        if isinstance(self._result, Exception):
            raise self._result
        if callable(self._result):
            res = self._result(processed)
        else:
            res = self._result
        return res, {"model": "fake-model", "attempts": 1, "duration_ms": 1.0, "repaired_json": False}

    async def extract_sources(self, sources):  # type: ignore[override]
        """Fixture result for multi-source runs; records the sources it was given."""
        self.calls += 1
        self.last_sources = list(sources)
        if isinstance(self._result, Exception):
            raise self._result
        if callable(self._result):
            res = self._result(sources)
        else:
            res = self._result
        return res, {"model": "fake-model", "attempts": 1, "duration_ms": 1.0, "repaired_json": False}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        GEMINI_API_KEY="test-key",
        GEMINI_MODEL="gemini-2.5-flash",
        MAX_INPUT_CHARS=12000,
        MIN_INPUT_CHARS=20,
        GEMINI_TIMEOUT_SECONDS=5,
        GEMINI_MAX_RETRIES=1,
        CORS_ORIGINS="",
        RATE_LIMIT_PER_MINUTE=50,
        APP_ENV="test",
        DATABASE_URL="sqlite:///:memory:",
        SEMANTIC_VERIFICATION_ENABLED=False,
    )


@pytest.fixture
def file_settings(tmp_path) -> Settings:
    """Settings backed by a temporary SQLite file (persistence across app restarts)."""
    return Settings(
        GEMINI_API_KEY="test-key",
        GEMINI_MODEL="gemini-2.5-flash",
        MAX_INPUT_CHARS=12000,
        MIN_INPUT_CHARS=20,
        GEMINI_TIMEOUT_SECONDS=5,
        GEMINI_MAX_RETRIES=1,
        CORS_ORIGINS="",
        RATE_LIMIT_PER_MINUTE=100,
        APP_ENV="test",
        DATABASE_URL=f"sqlite:///{tmp_path / 'test.db'}",
        SEMANTIC_VERIFICATION_ENABLED=False,
        OCR_ENABLED=False,
    )


def make_extraction(**overrides: Any) -> ExtractionResult:
    base: dict[str, Any] = {
        "project": RawProject(
            title="Bakery Website",
            project_type="business_website",
            project_type_reason="A local bakery wants a website.",
            objective="Create a website for a local bakery to showcase products and receive orders.",
            objective_quote="I need a website for my bakery",
            summary="A local bakery needs a modern website with menu and contact details.",
        ),
        "requirements": [],
        "deliverables": [],
        "design_preferences": [],
        "budget": RawBudget(),
        "timeline": RawTimeline(),
        "constraints": [],
        "integrations": [],
        "exclusions": [],
        "ambiguities": [],
        "contradictions": [],
        "open_questions": [],
    }
    base.update(overrides)
    return ExtractionResult.model_validate(base)


def req(
    id: str,
    title: str,
    description: str,
    quote: str,
    *,
    category: str = "functional",
    proposed: str = "confirmed",
    rationale: str = "Stated explicitly.",
    constraints: list[str] | None = None,
) -> RawRequirement:
    return RawRequirement(
        id=id,
        title=title,
        description=description,
        category=category,  # type: ignore[arg-type]
        proposed_classification=proposed,  # type: ignore[arg-type]
        source_quote=quote,
        constraints=constraints or [],
        rationale=rationale,
    )


def deliverable(title: str, quote: str, description: str = "") -> RawDeliverable:
    return RawDeliverable(title=title, description=description, source_quote=quote)
