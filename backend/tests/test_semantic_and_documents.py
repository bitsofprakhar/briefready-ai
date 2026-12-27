"""Round 3 tests: semantic verification (deterministic baseline + Gemini verifier integration)
and multimodal document extraction with provenance."""
from __future__ import annotations

import io
import zipfile

import pytest

from app.config import Settings
from app.schemas.analysis import FinalClassification
from app.schemas.extraction import RawProject, RawRequirement
from app.services import document_processor as dp
from app.services.input_processor import process_source
from app.services.semantic_engine import (
    SemanticVerifier,
    apply_semantic_verification,
    deterministic_semantic_check,
    is_optional_text,
)
from app.services.validation_engine import validate_extraction_multi
from tests.conftest import make_extraction
from tests.file_fixtures import make_docx, make_pdf, make_png

# --------------------------------------------------------------------------- deterministic semantic baseline

def test_baseline_entails_paraphrase():
    check = deterministic_semantic_check(
        "Contact form — Visitors can send enquiries through a contact form by email.",
        "We need a contact form on the website so visitors can send us enquiries by email.",
    )
    assert check.relation == "entails"
    assert check.method == "rules"
    assert check.confidence >= 0.5
    assert "supported" in check.explanation.lower()


def test_baseline_detects_polarity_contradiction():
    check = deterministic_semantic_check(
        "Blog — The website includes a blog with posts.",
        "We don't need a blog or a mobile app.",
    )
    assert check.relation == "contradicts"
    assert "negation" in check.explanation.lower()


def test_baseline_flags_unsupported_interpretation():
    check = deterministic_semantic_check(
        "CRM integration — Orders sync automatically with a CRM dashboard.",
        "Build an online store with a product catalogue, cart and checkout.",
    )
    assert check.relation == "not_entailed"
    assert "not present in the quote" in check.explanation


def test_baseline_marks_optional_wording():
    check = deterministic_semantic_check(
        "Newsletter — Visitors can subscribe to a newsletter.",
        "Maybe we could add a newsletter signup later.",
    )
    assert check.relation == "uncertain"
    assert check.optional is True
    assert is_optional_text("if possible, add dark mode")
    assert not is_optional_text("The site must have a contact form.")


def test_baseline_uncertain_when_quote_partially_supports():
    check = deterministic_semantic_check(
        "Photo gallery — The site shows photos of cakes.",
        "We want our menu and a contact form.",
    )
    assert check.relation in ("not_entailed", "uncertain")


# --------------------------------------------------------------------------- integration: downgrade only

class FakeSemanticVerifier:
    """Returns configured RawSemanticCheck-like objects without calling Gemini."""

    def __init__(self, settings, checks, contradictions=None, model="fake-semantic", fail=False):
        self.settings = settings
        self.checks = checks
        self.contradictions = contradictions or []
        self.model = model
        self.fail = fail
        self.calls = 0

    def is_configured(self):
        return True

    async def verify(self, requirements, sources):
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider down")
        from app.services.semantic_engine import RawSemanticCheck, RawSemanticContradiction

        return (
            {rid: RawSemanticCheck(**c) for rid, c in self.checks.items()},
            [RawSemanticContradiction(**c) for c in self.contradictions],
            self.model,
        )


def _settings(**overrides):
    base = dict(
        GEMINI_API_KEY="k", DATABASE_URL="sqlite:///:memory:", SEMANTIC_VERIFICATION_ENABLED=True,
        SEMANTIC_CONFIDENCE_THRESHOLD=0.6, SEMANTIC_MAX_CHECKS=20,
    )
    base.update(overrides)
    return Settings(**base)


def _validated(text: str, requirements: list[RawRequirement], settings: Settings):
    src = process_source("S1", "text", "Client request", text, settings, min_chars=1)
    extraction = make_extraction(
        project=RawProject(title="T", project_type="general_software", objective="O", objective_quote=""),
        requirements=requirements,
    )
    return validate_extraction_multi([src], extraction), [src]


def _req(id_, title, desc, quote, proposed="confirmed"):
    return RawRequirement(id=id_, title=title, description=desc, category="functional", proposed_classification=proposed, source_quote=quote, rationale="r")


@pytest.mark.asyncio
async def test_semantic_verifier_can_downgrade_but_never_upgrade():
    settings = _settings()
    text = "We want a simple contact form on the website. Maybe we could add a blog later."
    validated, sources = _validated(text, [
        _req("R1", "Contact form", "Visitors send messages through a contact form", "We want a simple contact form on the website"),
        _req("R2", "Blog", "The site includes a blog with posts", "Maybe we could add a blog later", proposed="unclear"),
        _req("R3", "Contact form spam protection", "The contact form blocks spam messages", "We want a simple contact form on the website"),
    ], settings)
    # R2 is proposed unclear and the AI verifier says entails: it must stay unclear (no upgrade).
    # R1 is confirmed and the AI verifier says not_entailed: it must be downgraded.
    verifier = FakeSemanticVerifier(settings, {
        "R1": {"id": "R1", "relation": "not_entailed", "confidence": 0.9, "explanation": "The quote does not mention messages."},
        "R2": {"id": "R2", "relation": "entails", "confidence": 0.9, "explanation": "The quote mentions a blog."},
    })
    warnings = await apply_semantic_verification(validated, settings, verifier, sources=sources)
    assert warnings == []
    assert verifier.calls == 1
    confirmed_titles = {r.title for r in validated.confirmed}
    unclear_titles = {r.title for r in validated.unclear}
    assert "Blog" not in confirmed_titles and "Blog" in unclear_titles
    # R1 was downgraded by the AI semantic verifier.
    r1 = next(r for r in validated.unclear if r.id == "R1")
    assert r1.final_classification == FinalClassification.UNCLEAR
    assert "semantic_not_entailed" in r1.review_flags
    assert any(c.method == "ai" and c.relation == "not_entailed" for c in r1.semantic_checks)


@pytest.mark.asyncio
async def test_optional_wording_never_enters_confirmed_scope():
    settings = _settings()
    text = "We need a booking page. Maybe we could add a loyalty programme later."
    validated, sources = _validated(text, [
        _req("R1", "Booking page", "A page where customers book appointments", "We need a booking page"),
        _req("R2", "Loyalty programme", "Customers earn loyalty points on each booking", "Maybe we could add a loyalty programme later"),
    ], settings)
    verifier = FakeSemanticVerifier(settings, {
        "R2": {"id": "R2", "relation": "entails", "confidence": 0.9, "optional": False, "explanation": "The quote mentions a loyalty programme."},
    })
    await apply_semantic_verification(validated, settings, verifier, sources=sources)
    titles = {r.title for r in validated.confirmed}
    assert "Loyalty programme" not in titles
    r2 = next(r for r in validated.unclear if r.title == "Loyalty programme")
    assert "optional_suggestion" in r2.review_flags


@pytest.mark.asyncio
async def test_ai_contradictions_require_verified_quotes_and_are_deduplicated():
    settings = _settings()
    text = "We need a booking page with online payments. Customers pay by card on the website."
    validated, sources = _validated(text, [
        _req("R1", "Booking page", "A page where customers book appointments", "We need a booking page with online payments"),
    ], settings)
    verifier = FakeSemanticVerifier(settings, {}, contradictions=[
        {"quote_a": "this quote does not exist anywhere", "quote_b": "Customers pay by card on the website.", "confidence": 0.9, "explanation": "Fabricated citation"},
        {"quote_a": "We need a booking page with online payments.", "quote_b": "Customers pay by card on the website.", "confidence": 0.9, "explanation": "Indirect conflict", "kind": "indirect"},
        {"quote_a": "We need a booking page with online payments.", "quote_b": "Customers pay by card on the website.", "confidence": 0.9, "explanation": "Duplicate pair", "kind": "indirect"},
    ])
    warnings = await apply_semantic_verification(validated, settings, verifier, sources=sources)
    codes = [w.code for w in warnings]
    assert "semantic_contradiction_unverified" in codes
    semantic = [c for c in validated.contradictions if c.detected_by == "semantic"]
    assert len(semantic) == 1
    assert semantic[0].quote_a and semantic[0].quote_b
    assert semantic[0].explanation == "Indirect conflict"


@pytest.mark.asyncio
async def test_semantic_verifier_failure_degrades_gracefully():
    settings = _settings()
    text = "We need a contact form on the website."
    validated, sources = _validated(text, [_req("R1", "Contact form", "Visitors send a message through a contact form", "We need a contact form on the website")], settings)
    verifier = FakeSemanticVerifier(settings, {}, fail=True)
    warnings = await apply_semantic_verification(validated, settings, verifier, sources=sources)
    assert any(w.code == "semantic_verification_unavailable" for w in warnings)
    # Deterministic results stand.
    assert any(r.id == "R1" for r in validated.confirmed)


@pytest.mark.asyncio
async def test_resolved_statements_supersede_rule_contradictions():
    settings = _settings()
    text = "I want online payments on the website, but customers should not be able to pay through the website."
    src = process_source("S1", "text", "Client request", text, settings, min_chars=1)
    validated = validate_extraction_multi([src], make_extraction())
    assert any(c.detected_by == "rules" for c in validated.contradictions)
    validated2 = validate_extraction_multi(
        [src], make_extraction(), resolved_statements=["I want online payments on the website", "customers should not be able to pay through the website"],
    )
    assert not any(c.detected_by == "rules" for c in validated2.contradictions)
    assert any(w.code == "contradiction_resolved_by_client" for w in validated2.warnings)


def test_semantic_verifier_parses_structured_json():
    from app.services.semantic_engine import _parse_semantic_json

    parsed = _parse_semantic_json(
        '```json\n{"checks":[{"id":"R1","relation":"entails","confidence":0.8,"optional":false,"explanation":"ok"}],'
        '"contradictions":[{"quote_a":"a","quote_b":"b","confidence":0.7,"explanation":"conflict"}]}\n```'
    )
    assert parsed.checks[0].relation == "entails"
    assert parsed.contradictions[0].quote_b == "b"
    with pytest.raises(ValueError):
        _parse_semantic_json("not json")


def test_semantic_verifier_not_configured_raises():
    settings = _settings(GEMINI_API_KEY="")
    verifier = SemanticVerifier(settings)
    assert verifier.is_configured() is False


@pytest.mark.asyncio
async def test_semantic_verifier_skips_models_this_key_cannot_use(monkeypatch):
    """A model that returns 404 for the configured key (e.g. gemini-2.5-flash for new keys)
    is skipped immediately and the fallback model's verdict is used."""
    from app.services.input_processor import process_source

    async def _no_sleep(_):
        return None

    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    settings = _settings(GEMINI_MODEL="retired-model", GEMINI_FALLBACK_MODELS="working-model")
    seen: list[str] = []

    class _NotFound(Exception):
        code = 404

    class _Models:
        def generate_content(self, **kwargs):
            seen.append(kwargs["model"])
            if kwargs["model"] == "retired-model":
                raise _NotFound("404 NOT_FOUND: model is no longer available")
            return type("R", (), {"text": '{"checks":[],"contradictions":[]}'})()

    verifier = SemanticVerifier(settings, client_factory=lambda s: type("C", (), {"models": _Models()})())
    req = type("Req", (), {
        "id": "R1", "title": "Contact form", "description": "Visitors send a message",
        "source_quote": "We need a contact form on the website", "quote_status": "verified", "source_id": "S1",
    })()
    src = process_source("S1", "text", "Client request", "We need a contact form on the website", settings, min_chars=1)
    checks, contradictions, model = await verifier.verify([req], [src])
    assert model == "working-model"
    assert checks == {} and contradictions == []
    assert seen == ["retired-model", "working-model"]


# --------------------------------------------------------------------------- document processing

def test_pdf_extraction_page_segments_and_offsets():
    settings = _settings()
    pdf = make_pdf(["Page one has the booking requirement.", "Page two has the payment requirement."])
    out = dp.extract_pdf(pdf, "brief.pdf", settings)
    assert out.kind == "pdf" and out.meta["page_count"] == 2
    assert [s.page_number for s in out.segments] == [1, 2]
    assert [s.label for s in out.segments] == ["Page 1", "Page 2"]
    for seg in out.segments:
        assert out.text[seg.start:seg.end] == seg.text
    assert "booking requirement" in out.segments[0].text
    assert "payment requirement" in out.segments[1].text


def test_pdf_rejects_non_pdf_and_corrupt():
    settings = _settings()
    with pytest.raises(dp.FileTypeUnsupportedError):
        dp.extract_pdf(b"not a pdf", "x.pdf", settings)
    with pytest.raises(dp.FileCorruptError):
        dp.extract_pdf(b"%PDF-1.4\nbroken", "x.pdf", settings)


def test_pdf_scanned_without_ocr_raises_clear_error():
    settings = _settings(OCR_ENABLED=True)
    pdf = make_pdf(["", ""])
    with pytest.raises(dp.ScannedPdfUnsupportedError):
        dp.extract_pdf(pdf, "scan.pdf", settings, ocr=None)


def test_docx_extraction_paragraphs_and_table_rows():
    settings = _settings()
    data = make_docx(["First paragraph about bookings.", "Second paragraph about payments."], table_rows=[["Feature", "Priority"], ["Online menu", "Must have"]])
    out = dp.extract_docx(data, "notes.docx", settings)
    assert out.kind == "docx"
    assert out.meta["paragraph_count"] == 2 and out.meta["table_row_count"] == 2
    kinds = [s.kind for s in out.segments]
    assert kinds == ["paragraph", "paragraph", "table_row", "table_row"]
    assert out.segments[2].text == "Feature | Priority"
    assert out.segments[3].label == "Table row 2"
    for seg in out.segments:
        assert out.text[seg.start:seg.end] == seg.text


def test_docx_zip_bomb_is_rejected():
    settings = _settings()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"0" * (60 * 1024 * 1024))
    with pytest.raises(dp.FileCorruptError):
        dp.extract_docx(buf.getvalue(), "bomb.docx", settings)


def test_docx_corrupt_raises():
    settings = _settings()
    with pytest.raises(dp.FileTypeUnsupportedError):
        dp.extract_docx(b"this is plain text, not a docx", "bad.docx", settings)
    with pytest.raises(dp.FileCorruptError):
        dp.extract_docx(b"PK\x03\x04garbage", "bad.docx", settings)


def test_image_extraction_uses_ocr_and_marks_no_coordinates():
    settings = _settings(OCR_ENABLED=True)

    class OCR:
        calls = 0

        def ocr_image(self, data, mime):
            OCR.calls += 1
            return "Wireframe: home page with a menu and a contact form"

    out = dp.extract_image(make_png(), "shot.png", "image/png", settings, ocr=OCR())
    assert OCR.calls == 1
    assert out.kind == "image" and out.meta["ocr_used"] is True
    assert out.meta["coordinates_available"] is False
    assert out.meta["image_ref"]
    assert out.label == "Screenshot: shot.png"
    assert out.segments[0].text == "Wireframe: home page with a menu and a contact form"


def test_image_rejects_bad_magic_and_without_ocr():
    settings = _settings(OCR_ENABLED=True)
    with pytest.raises(dp.FileTypeUnsupportedError):
        dp.extract_image(b"not an image", "x.png", "image/png", settings, ocr=None)
    with pytest.raises(dp.OCRUnavailableError):
        dp.extract_image(make_png(), "x.png", "image/png", settings, ocr=None)


def test_transcript_extraction_speakers_and_turns():
    text = (
        "Priya (Client): We need a salon booking website.\n"
        "Rahul (Developer): Should customers choose a stylist?\n"
        "Priya (Client): Yes, customers should choose a stylist when booking.\n"
    )
    out = dp.extract_transcript(text, "call.txt")
    assert out.kind == "transcript" and out.meta["speaker_turns"] is True
    assert len(out.segments) == 3
    assert [s.speaker for s in out.segments] == ["Priya (Client)", "Rahul (Developer)", "Priya (Client)"]
    assert out.segments[2].label == "Priya (Client) — turn 3"
    for seg in out.segments:
        assert text[seg.start:seg.end] == seg.text


def test_upload_dispatch_and_limits():
    settings = _settings(MAX_UPLOAD_BYTES=1024)
    with pytest.raises(dp.FileTypeUnsupportedError):
        dp.extract_from_upload("script.exe", "application/octet-stream", b"MZ", settings)
    with pytest.raises(dp.FileTooLargeError):
        dp.extract_from_upload("big.txt", "text/plain", ("hello " * 400).encode(), settings)
    with pytest.raises(dp.FileCorruptError):
        dp.extract_from_upload("bad.txt", "text/plain", b"\xff\xfe\x00bad", settings)
    with pytest.raises(dp.FileTypeUnsupportedError):
        dp.extract_from_upload("fake.txt", "text/plain", b"%PDF-1.4 stuff", settings)


def test_two_sources_get_unique_mask_placeholders_and_restore():
    settings = _settings()
    s1 = process_source("S1", "text", "Request", "Contact alice@example.com about the booking page.", settings, min_chars=1, mask_prefix="S1_")
    s2 = process_source("S2", "text", "Answer", "Email bob@example.com for invoices.", settings, min_chars=1, mask_prefix="S2_")
    assert "[S1_EMAIL_1]" in s1.masked_text and "alice@example.com" not in s1.masked_text
    assert "[S2_EMAIL_1]" in s2.masked_text and "bob@example.com" not in s2.masked_text
    from app.utils.masking import restore_placeholders
    merged = {**s1.mapping, **s2.mapping}
    assert restore_placeholders("see [S1_EMAIL_1] and [S2_EMAIL_1]", merged) == "see alice@example.com and bob@example.com"


# --------------------------------------------------------------------------- clarity vs support (final audit)

def test_vague_wish_is_uncertain_clarity_not_unsupported():
    """'Make it look sleek and classy' is supported as a wish (the quote says exactly that) but is
    not actionable; keyword overlap must not report it as 'not_entailed'."""
    for quote, claim in [
        ("The design should feel sleek and classy.", "Sleek design — The website looks sleek and classy."),
        ("Make the website look modern and premium.", "Modern premium design — The website should have a modern, premium look."),
        ("The site should load fast.", "Fast loading — Pages load quickly."),
        ("Please keep it affordable.", "Affordable pricing — The project stays within a low budget."),
        ("The app needs to be user-friendly.", "User-friendly — The app is easy to use."),
    ]:
        check = deterministic_semantic_check(claim, quote, quote)
        assert check.relation == "uncertain", (quote, check.relation, check.explanation)
        assert check.optional is False
        assert "vague or meta statement" in check.explanation


def test_concrete_requirement_still_entails_and_unsupported_still_flagged():
    # Concrete statements keep the normal support judgement.
    ok = deterministic_semantic_check(
        "CSV export — Monthly sales reports can be exported as CSV.",
        "The dashboard must export monthly sales reports as CSV files.",
    )
    assert ok.relation == "entails"
    bad = deterministic_semantic_check(
        "CRM integration — Orders sync automatically with a CRM dashboard.",
        "Build an online store with a product catalogue, cart and checkout.",
    )
    assert bad.relation == "not_entailed"


@pytest.mark.asyncio
async def test_meta_statement_about_wording_is_uncertain_clarity():
    """A vague-wording entry (synthesized by the validation engine) is a clarity issue, not an
    unsupported interpretation: its support is reported as uncertain, never not_entailed."""
    settings = _settings()
    text = "I need a modern website with our menu and a contact form."
    validated, sources = _validated(text, [], settings)
    vague_req = next(r for r in validated.unclear if "vague_wording" in r.review_flags)
    await apply_semantic_verification(validated, settings, None, sources=sources)
    check = vague_req.semantic_checks[0]
    assert check.relation == "uncertain"
    assert "vague" in check.explanation.lower()
    assert "semantic_not_entailed" not in vague_req.review_flags


class ClarityVerifier:
    """Fake Gemini verifier returning a clarity field."""

    def __init__(self, settings, checks):
        self.settings = settings
        self.checks = checks

    def is_configured(self):
        return True

    async def verify(self, requirements, sources):
        from app.services.semantic_engine import RawSemanticCheck

        return {rid: RawSemanticCheck(**c) for rid, c in self.checks.items()}, [], "fake"


@pytest.mark.asyncio
async def test_ai_clarity_vague_downgrades_while_support_is_recorded_as_entails():
    settings = _settings()
    text = "The design should feel sleek and classy."
    validated, sources = _validated(text, [
        _req("R1", "Sleek design", "The website looks sleek and classy", "The design should feel sleek and classy."),
        _req("R2", "Contact form", "Visitors send a message through a contact form", "The design should feel sleek and classy."),
    ], settings)
    verifier = ClarityVerifier(settings, {
        "R1": {"id": "R1", "relation": "entails", "clarity": "vague", "confidence": 0.9, "explanation": "The quote asks for a sleek and classy look."},
    })
    await apply_semantic_verification(validated, settings, verifier, sources=sources)
    r1 = next(r for r in validated.unclear if r.id == "R1")
    assert "semantic_uncertain" in r1.review_flags
    assert "semantic_not_entailed" not in r1.review_flags
    ai_check = next(c for c in r1.semantic_checks if c.method == "ai")
    assert ai_check.relation == "uncertain"
    assert "Clarity: vague" in ai_check.explanation
    assert "R1" not in {r.id for r in validated.confirmed}


@pytest.mark.asyncio
async def test_ai_clarity_clear_keeps_concrete_requirement_confirmed():
    settings = _settings()
    text = "The dashboard must export monthly sales reports as CSV files."
    validated, sources = _validated(text, [
        _req("R1", "CSV export", "Monthly sales reports can be exported as CSV", "The dashboard must export monthly sales reports as CSV files."),
    ], settings)
    verifier = ClarityVerifier(settings, {
        "R1": {"id": "R1", "relation": "entails", "clarity": "clear", "confidence": 0.95, "explanation": "The quote states the CSV export requirement."},
    })
    await apply_semantic_verification(validated, settings, verifier, sources=sources)
    assert any(r.id == "R1" for r in validated.confirmed)


@pytest.mark.asyncio
async def test_client_answer_that_resolved_a_contradiction_is_not_flagged_against_itself():
    settings = _settings()
    request_text = "I want online payments also, but customers should not be able to pay through the website."
    answer_text = "Customers only submit orders and pay outside the website. No online payments on the site."
    src1 = process_source("S1", "text", "Client request", request_text, settings, min_chars=1, mask_prefix="S1_")
    src2 = process_source("S2", "clarification_answer", "Client answer — payments", answer_text, settings, min_chars=1, mask_prefix="S2_")
    extraction = make_extraction(
        project=RawProject(title="T", project_type="general_software", objective="O", objective_quote=""),
        requirements=[
            _req("R1", "Order submission without site payment", "Customers submit orders and pay outside the website", "Customers only submit orders and pay outside the website."),
        ],
    )
    resolved = ["I want online payments also", "customers should not be able to pay through the website"]
    validated = validate_extraction_multi([src1, src2], extraction, resolved_statements=resolved)
    r1 = next(r for r in validated.confirmed + validated.unclear if r.id == "R1")
    assert "negation_without_evidence" not in r1.review_flags
    verifier = FakeSemanticVerifier(settings, {
        "R1": {"id": "R1", "relation": "contradicts", "confidence": 0.9, "explanation": "Answer negates the original statement."},
    })
    await apply_semantic_verification(validated, settings, verifier, sources=[src1, src2], resolved_statements=resolved)
    assert r1.final_classification == FinalClassification.CONFIRMED
    assert "semantic_contradiction" not in r1.review_flags
    assert "R1" in {r.id for r in validated.confirmed}


def test_gemini_ocr_uses_fallback_model_chain_and_backoff(monkeypatch):
    """OCR shares the Gemini quota with extraction: when the primary model is rate-limited it must
    fall back to the next configured model instead of failing immediately."""
    import time

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    settings = _settings(GEMINI_MODEL="primary-model", GEMINI_FALLBACK_MODELS="fallback-model", GEMINI_MAX_RETRIES=1)
    seen: list[str] = []

    class _RateLimit(Exception):
        code = 429

    class _Models:
        def generate_content(self, **kwargs):
            seen.append(kwargs["model"])
            if kwargs["model"] == "primary-model":
                raise _RateLimit("429 RESOURCE_EXHAUSTED")
            return type("R", (), {"text": '{"text": "Wireframe: Home page"}'})()

    class _Client:
        models = _Models()

    ocr = dp.GeminiOCR(settings, client_factory=lambda s: _Client())
    assert ocr.ocr_image(make_png(), "image/png") == "Wireframe: Home page"
    assert seen == ["primary-model", "primary-model", "fallback-model"], seen


def test_gemini_ocr_raises_clear_error_when_all_models_fail(monkeypatch):
    import time

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    settings = _settings(GEMINI_MODEL="primary-model", GEMINI_FALLBACK_MODELS="", GEMINI_MAX_RETRIES=0)

    class _Models:
        def generate_content(self, **kwargs):
            raise RuntimeError("503 unavailable")

    ocr = dp.GeminiOCR(settings, client_factory=lambda s: type("C", (), {"models": _Models()})())
    with pytest.raises(dp.OCRUnavailableError):
        ocr.ocr_image(make_png(), "image/png")
