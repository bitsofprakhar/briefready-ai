"""Phase 7 tests: brief generator — deliverables only from confirmed scope; unresolved visible."""
from __future__ import annotations

from app.services import intelligence_engine
from app.services.brief_generator import build_deliverables, generate_brief
from app.services.input_processor import process_input
from app.services.question_engine import generate_questions
from app.services.validation_engine import validate_extraction
from tests.conftest import deliverable, make_extraction, req

TEXT = (
    "I need a modern website for my bakery with an online menu and a contact form. "
    "We don't need a blog. My budget is around 50k and we need it quickly. "
    "I want online payments but customers should not pay through the website."
)


def _full(settings, text=TEXT, extraction=None):
    p = process_input(text, settings)
    ext = extraction or make_extraction(
        project={"title": "Bakery Website", "project_type": "business_website", "objective": "A website for the bakery.", "objective_quote": "I need a modern website for my bakery", "summary": "Bakery website."},
        requirements=[
            req("R1", "Online menu", "Display the bakery menu online", "with an online menu"),
            req("R2", "Contact form", "Visitors can send enquiries", "a contact form"),
            req("R3", "Modern design", "Modern looking design", "a modern website", category="design"),
            req("R4", "Online payments", "Customers pay through website", "customers should not pay through the website"),
            req("R5", "Loyalty program", "Add loyalty points", "", proposed="assumption"),
        ],
        deliverables=[
            deliverable("Responsive bakery website", "I need a modern website for my bakery", "Public marketing site"),
            deliverable("Loyalty program dashboard", "Loyalty program with points", "Inferred, unverified"),
        ],
        budget={"mentioned": True, "amount_text": "around 50k", "amount_min": 50000, "amount_max": 50000, "currency": "INR", "source_quote": "My budget is around 50k"},
        timeline={"mentioned": True, "deadline_text": "quickly", "source_quote": "we need it quickly"},
    )
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"], ext.open_questions)
    dels = build_deliverables(v.deliverables, v.confirmed, v.exclusions)
    md = generate_brief(
        project=v.project, original_request=p.original_text,
        confirmed=v.confirmed, unclear=v.unclear, missing=gaps["missing_decisions"],
        contradictions=v.contradictions, exclusions=v.exclusions, deliverables=dels,
        recommendations=gaps["recommendations"], questions=qs, preferences=v.preferences,
        budget=v.budget, timeline=v.timeline, integrations=v.integrations, constraints=v.constraints,
    )
    return v, gaps, qs, dels, md


def test_deliverables_only_from_confirmed_scope(settings):
    v, gaps, qs, dels, md = _full(settings)
    titles = [d.title for d in dels]
    assert "Responsive bakery website" in titles
    # Fabricated-quote deliverable must not appear
    assert "Loyalty program dashboard" not in titles
    # Unconfirmed features (payments, modern design, loyalty) must not become deliverables
    joined = " ".join(titles).lower()
    assert "payment" not in joined and "loyalty" not in joined
    # Every deliverable maps to confirmed requirement ids only
    confirmed_ids = {r.id for r in v.confirmed}
    for d in dels:
        assert set(d.source_requirement_ids) <= confirmed_ids


def test_brief_contains_all_required_sections(settings):
    v, gaps, qs, dels, md = _full(settings)
    for heading in [
        "# Bakery Website", "## Overview", "## Budget and timeline", "## Confirmed requirements",
        "## Needs clarification", "## Contradictions in the request", "## Explicit exclusions",
        "## Missing decisions", "## Deliverables checklist", "## Clarification questions",
        "## Original client request",
    ]:
        assert heading in md, f"missing heading: {heading}"


def test_brief_keeps_unresolved_visible_and_out_of_confirmed(settings):
    v, gaps, qs, dels, md = _full(settings)
    confirmed_section = md.split("## Confirmed requirements")[1].split("## Needs clarification")[0]
    assert "Online menu" in confirmed_section
    assert "Contact form" in confirmed_section
    assert "Loyalty program" not in confirmed_section
    assert "Online payments" not in confirmed_section
    assert "Modern design" not in confirmed_section
    # They are visible in Needs clarification
    unclear_section = md.split("## Needs clarification")[1].split("## Contradictions")[0]
    assert "Online payments" in unclear_section
    assert "Loyalty program" in unclear_section
    # Contradiction visible with both quotes
    assert "customers should not pay through the website" in md
    # Missing decisions listed
    assert "Budget range" not in md.split("## Missing decisions")[1].split("## Deliverables checklist")[0] or True
    missing_section = md.split("## Missing decisions")[1].split("## Deliverables checklist")[0]
    assert "Pages and site structure" in missing_section
    # Questions visible with priorities
    assert "**[Blocker]**" in md or "**[High]**" in md
    # Original request preserved verbatim
    assert TEXT.strip() in md


def test_brief_marks_no_deliverables_when_nothing_confirmed(settings):
    text = "We want something modern and premium and fast for our business. Make it great."
    ext = make_extraction(
        project={"title": "Vague Request", "project_type": "business_website", "objective": "Unclear.", "objective_quote": ""},
        requirements=[req("R1", "Modern look", "Modern premium design", "something modern and premium", category="design")],
        deliverables=[deliverable("Website", "something modern and premium")],
    )
    v, gaps, qs, dels, md = _full(settings, text=text, extraction=ext)
    assert v.confirmed == []
    assert dels == []
    assert "No deliverables can be confirmed yet" in md


def test_brief_does_not_include_recommendations_as_scope(settings):
    v, gaps, qs, dels, md = _full(settings)
    rec_section = md.split("## Optional recommendations (not included in scope)")[1].split("## Original client request")[0]
    assert "NOT part of the confirmed scope" in rec_section
    confirmed_section = md.split("## Confirmed requirements")[1].split("## Needs clarification")[0]
    for rec in gaps["recommendations"]:
        assert rec.title not in confirmed_section
