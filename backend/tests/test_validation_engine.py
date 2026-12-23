"""Phase 4 validation engine tests using controlled extraction fixtures."""
from __future__ import annotations

from app.schemas.analysis import FinalClassification, Priority, QuoteStatus
from app.schemas.extraction import RawAmbiguity, RawBudget, RawContradiction, RawExclusion, RawTimeline
from app.services.evidence import locate_quote
from app.services.input_processor import process_input
from app.services.validation_engine import (
    _conflict_type_of,
    detect_ambiguities,
    detect_rule_contradictions,
    validate_extraction,
)
from tests.conftest import make_extraction, req

SAMPLE = (
    "I need a modern website for my bakery with an online menu and a contact form. "
    "I want online payments, but customers should not be able to pay through the website. "
    "The design should look premium. We don't need a blog. "
    "My budget is around 50k and we need it quickly. Please contact me at owner@bakeryexample.com."
)


def _run(text: str, extraction, settings):
    processed = process_input(text, settings)
    return processed, validate_extraction(processed, extraction)


# ------------------------------------------------------------------ evidence verification

def test_exact_quote_verified_with_positions(settings):
    ext = make_extraction(requirements=[req("R1", "Online menu", "Show the menu online", "with an online menu")])
    processed, v = _run(SAMPLE, ext, settings)
    r = v.confirmed[0]
    assert r.quote_status == QuoteStatus.VERIFIED
    span = r.evidence[0]
    assert processed.original_text[span.start:span.end] == "with an online menu"


def test_fabricated_quote_is_rejected_and_never_confirmed(settings):
    ext = make_extraction(requirements=[
        req("R1", "Online ordering app", "Build a mobile ordering app", "We need a dedicated iOS and Android ordering app")
    ])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert r.quote_status == QuoteStatus.FABRICATED
    assert r.final_classification == FinalClassification.UNCLEAR
    assert "quote_fabricated" in r.review_flags
    assert v.confirmed == []


def test_ai_confirmed_without_quote_is_downgraded(settings):
    ext = make_extraction(requirements=[req("R1", "Loyalty program", "Add loyalty points", "", proposed="confirmed")])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert r.quote_status == QuoteStatus.ABSENT
    assert r.final_classification == FinalClassification.UNCLEAR
    assert r.is_inferred is True


def test_partial_quote_only_highlights_verified_fragment(settings):
    ext = make_extraction(requirements=[
        req("R1", "Menu and booking", "Show menu and table booking", "with an online menu and a table booking system")
    ])
    processed, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert r.quote_status == QuoteStatus.PARTIAL
    assert r.final_classification == FinalClassification.UNCLEAR
    assert len(r.evidence) == 1
    span = r.evidence[0]
    # The verified fragment exists verbatim inside the original; the fabricated tail is not included.
    highlighted = processed.original_text[span.start:span.end]
    assert "with an online menu" in highlighted
    assert "table booking" not in highlighted


def test_whitespace_normalised_quote_verified(settings):
    text = "I need a website for my bakery.\n\nWe want  an online menu   and contact form."
    ext = make_extraction(requirements=[req("R1", "Online menu", "Show menu online", "we want an online menu and contact form")])
    _, v = _run(text, ext, settings)
    r = v.confirmed[0]
    assert r.quote_status == QuoteStatus.NORMALIZED
    assert r.final_classification == FinalClassification.CONFIRMED


def test_masked_email_placeholder_restored_to_original_evidence(settings):
    ext = make_extraction(requirements=[
        req("R1", "Contact email", "Send enquiries to the bakery email", "Please contact me at [EMAIL_1].")
    ])
    processed, v = _run(SAMPLE, ext, settings)
    r = v.confirmed[0]
    assert r.quote_status == QuoteStatus.VERIFIED
    assert "owner@bakeryexample.com" in r.source_quote
    span = r.evidence[0]
    assert processed.original_text[span.start:span.end] == "Please contact me at owner@bakeryexample.com."


# ------------------------------------------------------------------ interpretation validation

def test_unsupported_number_in_interpretation_flagged(settings):
    ext = make_extraction(requirements=[
        req("R1", "Online menu", "Show a menu with 50 items and 12 categories", "with an online menu")
    ])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert "numeric_not_in_evidence" in r.review_flags
    assert r.final_classification == FinalClassification.UNCLEAR


def test_negated_quote_proposed_as_functional_requirement_is_not_confirmed(settings):
    ext = make_extraction(requirements=[
        req("R1", "Online payments", "Customers pay through the website", "customers should not be able to pay through the website")
    ])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert "negated_statement_as_requirement" in r.review_flags
    assert r.final_classification == FinalClassification.UNCLEAR
    assert v.confirmed == []


def test_exclusion_proposed_as_requirement_is_downgraded(settings):
    ext = make_extraction(requirements=[req("R1", "Blog", "Add a blog section", "We don't need a blog")])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert "negated_statement_as_requirement" in r.review_flags
    assert v.confirmed == []


def test_unsupported_addition_flagged(settings):
    ext = make_extraction(requirements=[
        req("R1", "Contact form", "Multi-step contact form with CRM sync and WhatsApp chatbot handoff",
            "a contact form")
    ])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert "unsupported_addition" in r.review_flags
    assert r.final_classification == FinalClassification.UNCLEAR


def test_vague_requirement_downgraded_to_unclear(settings):
    ext = make_extraction(requirements=[
        req("R1", "Premium design", "Create a premium looking design", "The design should look premium", category="design")
    ])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert "vague_wording" in r.review_flags
    assert "premium" in r.ambiguity_terms
    assert r.final_classification == FinalClassification.UNCLEAR


def test_clear_requirement_remains_confirmed(settings):
    ext = make_extraction(requirements=[req("R1", "Online menu", "Display the bakery menu on the website", "with an online menu")])
    _, v = _run(SAMPLE, ext, settings)
    r = v.confirmed[0]
    assert r.final_classification == FinalClassification.CONFIRMED
    assert r.review_flags == []


def test_assumption_never_confirmed(settings):
    ext = make_extraction(requirements=[
        req("R1", "SEO setup", "Set up basic SEO", "with an online menu", proposed="assumption")
    ])
    _, v = _run(SAMPLE, ext, settings)
    r = v.unclear[0]
    assert r.final_classification == FinalClassification.UNCLEAR
    assert r.proposed_classification == "assumption"


# ------------------------------------------------------------------ ambiguity detection

def test_vague_terms_detected(settings):
    text = "We want a modern, premium, user-friendly website that loads fast and looks professional. Budget is affordable."
    ambs = detect_ambiguities(text)
    terms = {a.term.lower() for a in ambs}
    for expected in ("modern", "premium", "user-friendly", "fast", "professional", "affordable"):
        assert expected in terms, f"missing {expected} in {terms}"
    assert all(a.evidence.text in text for a in ambs)


def test_vague_term_resolved_by_concrete_reference(settings):
    text = "Make the design modern like stripe.com and keep it minimal."
    ambs = detect_ambiguities(text)
    modern = [a for a in ambs if a.term.lower() == "modern"]
    assert modern and modern[0].resolved is True


def test_around_only_flagged_in_budget_context(settings):
    assert detect_ambiguities("We have around 20 products to list.") == []
    ambs = detect_ambiguities("Our budget is around 50,000 rupees.")
    assert any(a.term.lower() == "around" for a in ambs)


def test_asap_and_etc_detected(settings):
    ambs = detect_ambiguities("Need it ASAP with pages, products, payments etc.")
    terms = {a.term.lower() for a in ambs}
    assert "asap" in terms and "etc" in terms


def test_ai_ambiguity_with_fabricated_quote_ignored(settings):
    ext = make_extraction(ambiguities=[RawAmbiguity(quote="something that is not in the text", term="something", why="vague")])
    _, v = _run(SAMPLE, ext, settings)
    assert all(a.quote != "something that is not in the text" for a in v.ambiguities)


# ------------------------------------------------------------------ contradiction detection

def test_rule_contradiction_payment(settings):
    text = "I want online payments on the store, but customers should not be able to pay through the website."
    cons = detect_rule_contradictions(text)
    assert len(cons) == 1
    c = cons[0]
    assert c.severity == Priority.BLOCKER
    assert "online payments" in c.quote_a.lower()
    assert "pay through the website" in c.quote_b.lower()


def test_rule_contradiction_accounts(settings):
    text = "Customers should be able to create accounts and login. Actually we don't need user accounts at all."
    cons = detect_rule_contradictions(text)
    assert any("account" in c.title.lower() for c in cons)


def test_rule_contradiction_urgent_vs_flexible(settings):
    text = "This is urgent and we need it ASAP, but there is no rush and the timeline is flexible."
    cons = detect_rule_contradictions(text)
    assert any("urgent" in c.title.lower() for c in cons)


def test_no_false_contradiction_when_payment_merely_negated(settings):
    text = "We do not want online payments. Customers will pay cash on delivery."
    cons = detect_rule_contradictions(text)
    assert cons == []


def test_no_contradiction_in_consistent_request(settings):
    text = "Build a bakery website with an online menu, contact form and Google Maps. Budget 30,000 rupees, launch by 15 March."
    assert detect_rule_contradictions(text) == []


def test_model_contradiction_with_fabricated_quote_dropped(settings):
    ext = make_extraction(contradictions=[
        RawContradiction(quote_a="not in the request at all", quote_b="also not there", explanation="conflict")
    ])
    _, v = _run(SAMPLE, ext, settings)
    # Only the real rule-based payment contradiction remains
    assert all(c.detected_by == "rules" for c in v.contradictions)
    assert any(w.code == "contradiction_evidence_unverified" for w in v.warnings)


BAKERY_PAYMENT_AND_ACCOUNTS = (
    "Hi, I run a small bakery in Pune and I need a modern website for it. "
    "We want our menu, photos of cakes and a contact form. My budget is around 50k and we need it quickly. "
    "I want online payments and card payments, but customers should not be able to pay through the website. "
    "Customers should be able to create accounts and login, but we don't need user accounts at all."
)


def test_rule_contradictions_are_deduplicated_and_distinct_conflicts_preserved(settings):
    """Production regression: the bakery request asks for online payments AND card payments in the
    same clause, then rules website payments out. Both phrases matched the payment rule and expanded
    to the identical clause, producing the same conflict twice (CON-1 and CON-2). The duplicate must
    collapse to one conflict, while the genuinely distinct customer-accounts conflict is preserved."""
    cons = detect_rule_contradictions(BAKERY_PAYMENT_AND_ACCOUNTS)
    assert len(cons) == 2
    titles = [c.title for c in cons]
    assert titles.count("Online payments requested but website payments ruled out") == 1
    assert titles.count("Customer accounts requested but accounts ruled out") == 1
    # Every conflict has a unique (normalised type, unordered evidence pair) identity
    signatures = {
        (_conflict_type_of(c, BAKERY_PAYMENT_AND_ACCOUNTS), tuple(sorted(((c.evidence_a.start, c.evidence_a.end), (c.evidence_b.start, c.evidence_b.end)))))
        for c in cons
    }
    assert len(signatures) == len(cons)
    # Quotes still reproduce exact text at their recorded positions
    for c in cons:
        assert BAKERY_PAYMENT_AND_ACCOUNTS[c.evidence_a.start:c.evidence_a.end] == c.quote_a
        assert BAKERY_PAYMENT_AND_ACCOUNTS[c.evidence_b.start:c.evidence_b.end] == c.quote_b
        assert c.quote_a.strip() and c.quote_b.strip()


def test_duplicate_contradiction_ids_sequential_after_dedupe(settings):
    """Ids must stay sequential (CON-1, CON-2) when a duplicate is removed."""
    cons = detect_rule_contradictions(BAKERY_PAYMENT_AND_ACCOUNTS)
    assert [c.id for c in cons] == [f"CON-{i}" for i in range(1, len(cons) + 1)]


def test_distinct_contradictions_from_separate_sentences_are_preserved(settings):
    """Two contradictions of the same type in different sentences are genuinely distinct."""
    text = (
        "I want online payments on the booking page. Customers should not be able to pay through the website. "
        "We also need online payments for gift cards. Customers should not be able to pay through the website."
    )
    cons = detect_rule_contradictions(text)
    assert len(cons) == 2
    assert cons[0].evidence_a.start != cons[1].evidence_a.start


def test_duplicate_phrases_in_one_sentence_produce_one_contradiction(settings):
    text = "I want online payments, UPI and card payments. However, customers should not be able to pay through the website."
    cons = detect_rule_contradictions(text)
    assert len(cons) == 1
    assert cons[0].title == "Online payments requested but website payments ruled out"


def test_model_contradiction_duplicating_rule_is_dropped_in_either_order(settings):
    """A model-proposed conflict with the same normalised type and statements as a rule-based one
    is a duplicate even when the two quotes are returned in the opposite order."""
    ext = make_extraction(contradictions=[
        RawContradiction(
            quote_a="customers should not be able to pay through the website",
            quote_b="I want online payments",
            explanation="conflict",
        ),
        RawContradiction(
            quote_a="I want online payments",
            quote_b="customers should not be able to pay through the website",
            explanation="conflict",
        ),
    ])
    _, v = _run(BAKERY_PAYMENT_AND_ACCOUNTS, ext, settings)
    assert len([c for c in v.contradictions if "payment" in c.title.lower()]) == 1
    assert [c.detected_by for c in v.contradictions if "payment" in c.title.lower()] == ["rules"]


def test_model_contradiction_with_short_fragments_duplicating_rule_is_dropped(settings):
    """Model quotes that are fragments of the same conflicting statements (so the fragments
    alone do not contain the rule wording) still normalise to the same conflict type via the
    sentences containing them, and are dropped as duplicates."""
    ext = make_extraction(contradictions=[
        RawContradiction(quote_a="online payments", quote_b="pay through the website", explanation="conflict"),
    ])
    _, v = _run(BAKERY_PAYMENT_AND_ACCOUNTS, ext, settings)
    assert len([c for c in v.contradictions if "payment" in c.title.lower()]) == 1
    assert [c.detected_by for c in v.contradictions if "payment" in c.title.lower()] == ["rules"]


def test_distinct_model_contradiction_is_preserved(settings):
    """A model-proposed conflict about different statements is not swallowed by the rule conflict."""
    text = (
        "I want online payments, but customers should not be able to pay through the website. "
        "The logo should be blue. Actually make the logo red."
    )
    ext = make_extraction(contradictions=[
        RawContradiction(quote_a="The logo should be blue", quote_b="make the logo red", explanation="colour conflict"),
    ])
    _, v = _run(text, ext, settings)
    assert len(v.contradictions) == 2
    assert {c.detected_by for c in v.contradictions} == {"rules", "ai"}
    assert [c.id for c in v.contradictions] == ["CON-1", "CON-2"]


# ------------------------------------------------------------------ budget / timeline validation

def test_budget_vague_around_and_currency(settings):
    ext = make_extraction(budget=RawBudget(
        mentioned=True, amount_text="around 50k", amount_min=50000, amount_max=50000,
        currency="INR", source_quote="My budget is around 50k",
    ))
    _, v = _run(SAMPLE, ext, settings)
    b = v.budget
    assert b.mentioned and b.amount_min == 50000
    assert b.quote_status == QuoteStatus.VERIFIED
    # "around" is flagged as vague
    assert any(a.term.lower() == "around" for a in v.ambiguities)


def test_budget_fabricated_amount_discarded(settings):
    ext = make_extraction(budget=RawBudget(
        mentioned=True, amount_text="2 lakh", amount_min=200000, amount_max=200000,
        source_quote="My budget is around 50k",
    ))
    _, v = _run(SAMPLE, ext, settings)
    assert v.budget.amount_min is None
    assert any("does not appear" in n for n in v.budget.review_notes)


def test_budget_unsupported_entirely_ignored(settings):
    text = "I need a portfolio website with a gallery and contact page for my photography work."
    ext = make_extraction(budget=RawBudget(mentioned=True, amount_text="5000", amount_min=5000, amount_max=5000, source_quote="budget is 5000"))
    _, v = _run(text, ext, settings)
    assert v.budget.mentioned is False
    assert any(w.code == "budget_unsupported" for w in v.warnings)


def test_multiple_budgets_flagged(settings):
    text = "I need an e-commerce website. My budget is 40,000 rupees but my partner said budget is 80,000 rupees. Launch by 10 May 2026."
    ext = make_extraction(budget=RawBudget(
        mentioned=True, amount_text="40,000 and 80,000", amount_min=40000, amount_max=80000,
        currency="INR", source_quote="My budget is 40,000 rupees",
    ))
    _, v = _run(text, ext, settings)
    assert any("Multiple budget" in n for n in v.budget.review_notes)
    assert any(w.code == "multiple_budgets" for w in v.warnings)


def test_phone_number_and_page_counts_are_not_multiple_budgets(settings):
    text = (
        "I need a 6-page website for my bakery. My budget is around 50k. "
        "Please contact me at owner@bakery.example or 98765 43210. Launch by 20 April 2026."
    )
    ext = make_extraction(budget=RawBudget(
        mentioned=True, amount_text="around 50k", amount_min=50000, amount_max=50000,
        currency="INR", source_quote="My budget is around 50k",
    ))
    _, v = _run(text, ext, settings)
    assert not any("Multiple budget" in n for n in v.budget.review_notes)
    assert not any(w.code == "multiple_budgets" for w in v.warnings)


def test_exact_deadline_iso_verified(settings):
    text = "I need a portfolio website with a gallery. Please launch by 15 March 2026."
    ext = make_extraction(timeline=RawTimeline(
        mentioned=True, deadline_text="by 15 March 2026", deadline_iso="2026-03-15", is_fixed=True,
        source_quote="Please launch by 15 March 2026",
    ))
    _, v = _run(text, ext, settings)
    t = v.timeline
    assert t.deadline_iso == "2026-03-15"
    assert t.is_fixed is True
    assert t.quote_status == QuoteStatus.VERIFIED


def test_fabricated_deadline_iso_discarded(settings):
    text = "I need a portfolio website with a gallery. We want to launch soon."
    ext = make_extraction(timeline=RawTimeline(
        mentioned=True, deadline_text="by 15 March 2026", deadline_iso="2026-03-15", is_fixed=True,
        source_quote="We want to launch soon",
    ))
    _, v = _run(text, ext, settings)
    assert v.timeline.deadline_iso == ""
    assert v.timeline.is_fixed is False
    assert any("calendar date" in n for n in v.timeline.review_notes)


def test_vague_deadline_quickly_is_flagged_not_confirmed(settings):
    ambs = detect_ambiguities("I need the website delivered quickly.")
    assert any(a.term.lower() == "quickly" for a in ambs)


def test_exclusions_with_verified_quote_kept(settings):
    ext = make_extraction(exclusions=[RawExclusion(title="Blog", description="No blog", source_quote="We don't need a blog.")])
    _, v = _run(SAMPLE, ext, settings)
    assert len(v.exclusions) == 1
    assert v.exclusions[0].title == "Blog"
    assert v.exclusions[0].quote_status == QuoteStatus.VERIFIED


def test_exclusion_with_fabricated_quote_dropped(settings):
    ext = make_extraction(exclusions=[RawExclusion(title="Mobile app", description="No app", source_quote="We do not want any mobile app")])
    _, v = _run(SAMPLE, ext, settings)
    assert v.exclusions == []
    assert any(w.code == "exclusion_evidence_unverified" for w in v.warnings)


def test_locate_quote_does_not_snap_to_unrelated_text():
    status, spans = locate_quote("We want a free iPhone for every customer", "We want a website for customers.")
    assert status == QuoteStatus.FABRICATED and spans == []
