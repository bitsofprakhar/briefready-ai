"""Phase 3/8 tests: extraction parsing, error classification, retries, API contract."""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.extraction import ExtractionResult
from app.services.ai_extractor import AIExtractor, parse_extraction
from app.utils.errors import (
    AIExtractionError,
    AIInvalidResponseError,
    AINotConfiguredError,
    AIRateLimitError,
    AITimeoutError,
    AIUnavailableError,
)
from tests.conftest import FakeExtractor, make_extraction, req

VALID_JSON = json.dumps({
    "project": {"title": "T", "project_type": "business_website", "objective": "O", "objective_quote": ""},
    "requirements": [],
})


# ------------------------------------------------------------------ parsing

def test_parse_valid_json():
    result, repaired = parse_extraction(VALID_JSON)
    assert isinstance(result, ExtractionResult)
    assert repaired is False
    assert result.project.title == "T"


def test_parse_fenced_json():
    result, _ = parse_extraction(f"```json\n{VALID_JSON}\n```")
    assert result.project.title == "T"


def test_parse_json_with_prose_and_trailing_comma_is_repaired():
    raw = 'Here is the extraction:\n{"project": {"title": "T", "project_type": "business_website", "objective": "O",}, "requirements": [],}\nHope this helps.'
    result, repaired = parse_extraction(raw)
    assert result.project.title == "T"
    assert repaired is True


def test_parse_nested_wrapper():
    raw = json.dumps({"extraction": json.loads(VALID_JSON)})
    result, repaired = parse_extraction(raw)
    assert result.project.title == "T" and repaired is True


def test_parse_empty_raises_invalid():
    with pytest.raises(AIInvalidResponseError):
        parse_extraction("")


def test_parse_malformed_raises_invalid():
    with pytest.raises(AIInvalidResponseError):
        parse_extraction("{not valid json at all")


def test_parse_wrong_shape_raises_invalid():
    with pytest.raises(AIInvalidResponseError):
        parse_extraction(json.dumps({"project": {"title": "T"}, "requirements": "not-a-list"}))


def test_parse_unknown_enum_raises_invalid():
    bad = json.dumps({"project": {"title": "T", "project_type": "spaceship", "objective": "O"}})
    with pytest.raises(AIInvalidResponseError):
        parse_extraction(bad)


# ------------------------------------------------------------------ error classification & retries

class _FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _FakeResp:
    def __init__(self, text):
        self.text = text


class _FakeClient:
    def __init__(self, outcomes):
        self.models = _FakeModels(outcomes)


class _RateLimitErr(Exception):
    code = 429


class _UnavailableErr(Exception):
    pass


_UnavailableErr.__name__ = "ServerError"


def _extractor(settings, outcomes):
    holder = {"client": _FakeClient(outcomes)}

    def factory(s):
        return holder["client"]

    return AIExtractor(settings, client_factory=factory), holder


def _processed(settings):
    from app.services.input_processor import process_input
    return process_input("I need a simple portfolio website with a gallery and a contact form.", settings)


def test_extractor_success_and_metadata(settings):
    ext, holder = _extractor(settings, [_FakeResp(VALID_JSON)])
    result, meta = asyncio.run(ext.extract(_processed(settings)))
    assert result.project.title == "T"
    assert meta["attempts"] == 1
    assert holder["client"].models.calls == 1


def test_extractor_retries_rate_limit_then_succeeds(settings, monkeypatch):
    async def _no_sleep(_):  # speed up backoff in tests
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    ext, holder = _extractor(settings, [_RateLimitErr("429 quota"), _FakeResp(VALID_JSON)])
    result, meta = asyncio.run(ext.extract(_processed(settings)))
    assert result.project.title == "T"
    assert meta["attempts"] == 2
    assert holder["client"].models.calls == 2


def test_extractor_rate_limit_exhausted(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    ext, _ = _extractor(settings, [_RateLimitErr("429 quota")])
    with pytest.raises(AIRateLimitError):
        asyncio.run(ext.extract(_processed(settings)))


def test_extractor_retries_malformed_then_succeeds(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    ext, holder = _extractor(settings, [_FakeResp("not json"), _FakeResp(VALID_JSON)])
    result, meta = asyncio.run(ext.extract(_processed(settings)))
    assert result.project.title == "T" and meta["attempts"] == 2


def test_extractor_malformed_exhausted(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    ext, _ = _extractor(settings, [_FakeResp("not json")])
    with pytest.raises(AIInvalidResponseError):
        asyncio.run(ext.extract(_processed(settings)))


def test_extractor_unavailable_exhausted(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    ext, _ = _extractor(settings, [_UnavailableErr("503 unavailable")])
    with pytest.raises(AIUnavailableError):
        asyncio.run(ext.extract(_processed(settings)))


def test_extractor_timeout(settings, monkeypatch):
    import time as _time

    settings.gemini_timeout_seconds = 0.05
    settings.gemini_max_retries = 0
    ext = AIExtractor(settings)

    class _SlowModels:
        def generate_content(self, **kwargs):
            _time.sleep(2.6)
            return _FakeResp(VALID_JSON)

    class _SlowClient:
        models = _SlowModels()

    ext._build_client = lambda: _SlowClient()  # type: ignore[method-assign]
    with pytest.raises(AITimeoutError):
        asyncio.run(ext.extract(_processed(settings)))


def test_extractor_not_configured(settings):
    settings.gemini_api_key = ""
    ext = AIExtractor(settings)
    with pytest.raises(AINotConfiguredError):
        asyncio.run(ext.extract(_processed(settings)))


def test_extractor_uses_fallback_model_when_primary_unavailable(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    settings.gemini_max_retries = 0
    settings.gemini_fallback_models = "gemini-fallback"
    seen_models = []

    class _Models:
        def generate_content(self, **kwargs):
            seen_models.append(kwargs.get("model"))
            if kwargs.get("model") == settings.gemini_model:
                raise _UnavailableErr("503 unavailable")
            return _FakeResp(VALID_JSON)

    class _Client:
        models = _Models()

    holder = {"client": _Client()}
    ext = AIExtractor(settings, client_factory=lambda s: holder["client"])
    result, meta = asyncio.run(ext.extract(_processed(settings)))
    assert result.project.title == "T"
    assert meta["model"] == "gemini-fallback"
    assert meta["attempts"] == 2
    assert seen_models == [settings.gemini_model, "gemini-fallback"]


def test_extractor_moves_on_immediately_when_model_not_found(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    settings.gemini_max_retries = 2
    settings.gemini_fallback_models = "gemini-fallback"
    calls = []

    class _NotFoundErr(Exception):
        code = 404

    class _Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs.get("model"))
            if kwargs.get("model") == settings.gemini_model:
                raise _NotFoundErr("404 NOT_FOUND")
            return _FakeResp(VALID_JSON)

    class _Client:
        models = _Models()

    ext = AIExtractor(settings, client_factory=lambda s: _Client())
    result, meta = asyncio.run(ext.extract(_processed(settings)))
    assert meta["model"] == "gemini-fallback"
    assert calls == [settings.gemini_model, "gemini-fallback"]


def test_extractor_does_not_fall_back_on_credential_error(settings, monkeypatch):
    async def _no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    settings.gemini_max_retries = 0
    settings.gemini_fallback_models = "gemini-fallback"
    calls = []

    class _AuthErr(Exception):
        code = 401

    class _Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs.get("model"))
            raise _AuthErr("API key not valid")

    class _Client:
        models = _Models()

    ext = AIExtractor(settings, client_factory=lambda s: _Client())
    with pytest.raises(AIExtractionError):
        asyncio.run(ext.extract(_processed(settings)))
    assert calls == [settings.gemini_model]


# ------------------------------------------------------------------ API

def _client(settings, extractor):
    app = create_app(settings=settings, extractor=extractor)
    return TestClient(app)


def test_health_ok(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["ai_configured"] is True
    assert body["model"] == "gemini-2.5-flash"


def test_default_gemini_model_is_available_to_new_keys():
    """New Gemini keys get 404 for gemini-2.5-flash; the built-in default must be a usable model."""
    from app.config import Settings

    s = Settings(_env_file=None, GEMINI_API_KEY="k")
    assert s.gemini_model == "gemini-3.5-flash-lite"
    assert Settings(_env_file=None, GEMINI_MODEL="  ").gemini_model == "gemini-3.5-flash-lite"


def test_health_degraded_without_key(settings):
    settings.gemini_api_key = ""
    app = create_app(settings=settings)
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "degraded" and r.json()["ai_configured"] is False


def test_analyze_success_contract(settings):
    text = "I need a modern website for my bakery with an online menu and a contact form. Budget around 50k."
    ext = FakeExtractor(settings, make_extraction(requirements=[req("R1", "Online menu", "Show menu online", "with an online menu")]))
    client = _client(settings, ext)
    r = client.post("/api/analyze", json={"text": text})
    assert r.status_code == 200
    body = r.json()
    for key in [
        "request_id", "original_request", "project", "confirmed_requirements", "unclear_requirements",
        "missing_decisions", "contradictions", "exclusions", "deliverables", "recommendations",
        "questions", "brief", "validation_warnings", "stages", "input_stats", "extraction_meta",
        "budget", "timeline",
    ]:
        assert key in body, key
    assert body["original_request"] == text
    assert body["confirmed_requirements"][0]["source_quote"] == "with an online menu"
    span = body["confirmed_requirements"][0]["evidence"][0]
    assert text[span["start"]:span["end"]] == "with an online menu"
    # All six stages reported as completed
    assert [s["stage"] for s in body["stages"]] == [
        "input_processing", "ai_extraction", "evidence_validation",
        "requirement_intelligence", "question_generation", "brief_generation",
    ]
    assert all(s["status"] == "completed" for s in body["stages"])
    assert r.headers.get("cache-control") == "no-store"


def test_analyze_streams_real_stage_events(settings):
    text = "I need a simple portfolio website with a gallery and a contact form for my photography."
    ext = FakeExtractor(settings, make_extraction(requirements=[req("R1", "Gallery", "Photo gallery", "with a gallery")]))
    client = _client(settings, ext)
    with client.stream("POST", "/api/analyze", json={"text": text}, headers={"Accept": "application/x-ndjson"}) as r:
        assert r.status_code == 200
        lines = [json.loads(line) for line in r.iter_lines() if line.strip()]
    stage_events = [e for e in lines if e["type"] == "stage"]
    assert [e["stage"]["stage"] for e in stage_events] == [
        "input_processing", "ai_extraction", "evidence_validation",
        "requirement_intelligence", "question_generation", "brief_generation",
    ]
    assert all(e["stage"]["status"] == "completed" for e in stage_events)
    assert lines[-1]["type"] == "result"
    assert lines[-1]["data"]["original_request"] == text


def test_analyze_stream_reports_error_event(settings):
    ext = FakeExtractor(settings, AIRateLimitError("The AI service rate limit was reached."))
    client = _client(settings, ext)
    with client.stream("POST", "/api/analyze", json={"text": "I need a website for my bakery with menu and contact form."}, headers={"Accept": "application/x-ndjson"}) as r:
        lines = [json.loads(line) for line in r.iter_lines() if line.strip()]
    # Only stages that truly completed are reported; extraction did not complete.
    assert [e["stage"]["stage"] for e in lines if e["type"] == "stage"] == ["input_processing"]
    assert lines[-1]["type"] == "error"
    assert lines[-1]["error"]["code"] == "ai_rate_limited"
    assert lines[-1]["error"]["retryable"] is True


def test_analyze_empty_input_422(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.post("/api/analyze", json={"text": "   "})
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "invalid_input"
    assert body["error"]["retryable"] is False


def test_analyze_oversized_input_413(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.post("/api/analyze", json={"text": "a" * (settings.max_input_chars + 10)})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "input_too_large"


def test_analyze_missing_field_422(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.post("/api/analyze", json={})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_input"


def test_analyze_ai_error_maps_status_and_no_text_echo(settings):
    ext = FakeExtractor(settings, AIRateLimitError("The AI service rate limit was reached. Wait a moment and retry."))
    client = _client(settings, ext)
    secret_text = "I need a website for my bakery. Contact owner@bakeryexample.com please."
    r = client.post("/api/analyze", json={"text": secret_text})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "ai_rate_limited"
    assert "owner@bakeryexample.com" not in r.text


def test_analyze_not_configured_503(settings):
    ext = FakeExtractor(settings, AINotConfiguredError("AI extraction is not configured on the server."))
    client = _client(settings, ext)
    r = client.post("/api/analyze", json={"text": "I need a website for my bakery with menu and contact form."})
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_not_configured"


def test_analyze_unexpected_error_is_structured_500(settings):
    ext = FakeExtractor(settings, RuntimeError("boom with secret details"))
    client = _client(settings, ext)
    r = client.post("/api/analyze", json={"text": "I need a website for my bakery with menu and contact form."})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "boom" not in r.text


def test_rate_limit_returns_429(settings):
    settings.rate_limit_per_minute = 2
    ext = FakeExtractor(settings, make_extraction())
    client = _client(settings, ext)
    text = "I need a simple portfolio website with a gallery and a contact form."
    assert client.post("/api/analyze", json={"text": text}).status_code == 200
    assert client.post("/api/analyze", json={"text": text}).status_code == 200
    r = client.post("/api/analyze", json={"text": text})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "rate_limited"
    assert "retry-after" in {k.lower() for k in r.headers}


def test_unknown_route_structured_404(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_security_headers_present(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"


def test_cors_not_enabled_by_default(settings):
    client = _client(settings, FakeExtractor(settings, make_extraction()))
    r = client.options("/api/analyze", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_parse_caps_oversized_lists():
    """Gemini rejects list max_length in the response schema, so caps are enforced after parsing."""
    big = {
        "project": {"title": "T", "project_type": "business_website", "objective": "O"},
        "requirements": [
            {"id": f"R{i}", "title": "t", "description": "d", "category": "functional",
             "proposed_classification": "confirmed", "source_quote": "", "rationale": "r"}
            for i in range(60)
        ],
        "exclusions": [{"title": "x", "source_quote": "q"} for _ in range(30)],
    }
    result, _ = parse_extraction(json.dumps(big))
    assert len(result.requirements) == 40
    assert len(result.exclusions) == 15
