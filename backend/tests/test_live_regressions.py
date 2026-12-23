"""Regression tests for bugs found during live Gemini evaluation (12 real-world requests).

Each test reproduces a real false positive / false negative observed with live model output.
"""
from __future__ import annotations

from app.schemas.analysis import FinalClassification, QuoteStatus
from app.schemas.extraction import RawBudget, RawProject, RawTimeline
from app.services import intelligence_engine
from app.services.input_processor import process_input
from app.services.question_engine import generate_questions
from app.services.validation_engine import (
    _conflict_type_of,
    _validate_requirement,
    detect_ambiguities,
    validate_extraction,
)
from app.utils.text import split_sentences
from tests.conftest import FakeExtractor, make_extraction, req

# ------------------------------------------------------------------ unsupported_addition false positives

AI_TEXT = (
    "We want an AI chatbot on our clinic website that answers patient questions using our uploaded PDF documents. "
    "It should use Google Gemini and show the source for each answer. Patients may share health details so privacy is important. "
    "The AI must be accurate and should not make up answers. Please advise on the cost."
)


def test_paraphrase_is_not_flagged_as_unsupported_addition(settings):
    """Live: 'Show source for each answer' / 'Display the source reference for every answer provided by the chatbot'
    was downgraded because paraphrase words (display, provided, every, reference) were counted as additions."""
    ext = make_extraction(
        project=RawProject(title="Clinic AI Chatbot", project_type="ai_application", objective="Chatbot.", objective_quote="AI chatbot"),
        requirements=[
            req("R4", "Show source for each answer", "Display the source reference for every answer provided by the chatbot.", "show the source for each answer."),
        ],
    )
    p = process_input(AI_TEXT, settings)
    v = validate_extraction(p, ext)
    assert [r.id for r in v.confirmed] == ["R4"]
    assert "unsupported_addition" not in v.unclear[0].review_flags if v.unclear else True


def test_morphological_variants_are_not_unsupported_additions(settings):
    text = "Patients may share health details so privacy is important."
    raw = req("R5", "Protect privacy", "Ensure privacy and secure handling of health details shared by patients.", "Patients may share health details so privacy is important.", category="legal_compliance", proposed="unclear")
    p = process_input(text + " We need a website for the clinic as well.", settings)
    r = _validate_requirement(raw, 1, p, [], [], [])
    assert "unsupported_addition" not in r.review_flags


def test_genuine_unsupported_addition_still_flagged(settings):
    text = "I need a bakery website with a contact form."
    raw = req("R1", "Contact form", "Contact form with 12 custom fields and CRM integration with HubSpot and automatic lead scoring", "contact form")
    p = process_input(text, settings)
    r = _validate_requirement(raw, 1, p, [], [], [])
    assert "unsupported_addition" in r.review_flags


# ------------------------------------------------------------------ contradiction-labelled negation

def test_contradiction_span_does_not_also_report_negation_dropped(settings):
    text = "I want online payments also, but customers should not be able to pay through the website."
    ext = make_extraction(requirements=[req("R4", "Online payments capability", "Include online payment features", text)])
    p = process_input(text + " Contact us for a bakery website.", settings)
    v = validate_extraction(p, ext)
    r = v.unclear[0]
    assert "negated_statement_as_requirement" in r.review_flags
    assert "contradiction" in r.review_flags
    assert "possible_negation_dropped" not in r.review_flags


# ------------------------------------------------------------------ budget with no figure

def test_budget_talked_about_without_figure_is_missing_budget(settings):
    text = AI_TEXT
    ext = make_extraction(
        project=RawProject(title="Clinic AI Chatbot", project_type="ai_application", objective="x", objective_quote="AI chatbot"),
        budget=RawBudget(mentioned=True, amount_text="", notes="Client requested advice on the cost.", source_quote="Please advise on the cost."),
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    assert v.budget.mentioned is False
    assert any("does not state a figure" in n for n in v.budget.review_notes)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert "budget_range" in {m.key for m in gaps["missing_decisions"]}


def test_budget_with_figure_kept(settings):
    text = "I need a bakery website with a menu. My budget is around 50k. Please advise on the timeline."
    ext = make_extraction(
        project=RawProject(title="Bakery", project_type="business_website", objective="x", objective_quote=""),
        budget=RawBudget(mentioned=True, amount_text="around 50k", amount_min=None, amount_max=50000, currency="INR", is_flexible=True, source_quote="My budget is around 50k"),
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    assert v.budget.mentioned is True
    assert v.budget.amount_max == 50000
    assert v.budget.source_quote == "My budget is around 50k"


# ------------------------------------------------------------------ event-anchored deadline

def test_event_anchored_deadline_kept_and_flagged(settings):
    text = "We want a gym website with class booking and online payments. Budget is Rs 80,000. Launch before Diwali."
    ext = make_extraction(
        project=RawProject(title="Gym", project_type="business_website", objective="x", objective_quote=""),
        timeline=RawTimeline(mentioned=True, deadline_text="before Diwali", is_fixed=True, source_quote="Launch before Diwali."),
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    assert v.timeline.mentioned is True
    assert v.timeline.deadline_iso == ""
    assert v.timeline.is_fixed is True
    assert any("Diwali" in n for n in v.timeline.review_notes)
    assert any(w.code == "event_anchored_deadline" for w in v.warnings)


# ------------------------------------------------------------------ sentence splitter / inspired by

def test_sentence_splitter_keeps_domains_and_abbreviations_intact():
    assert [s.strip() for _, _, s in split_sentences("Use a warm style inspired by kinfolk.com.")] == ["Use a warm style inspired by kinfolk.com."]
    assert [s.strip() for _, _, s in split_sentences("Check e.g. stripe.com for style. It should look premium.")] == [
        "Check e.g. stripe.com for style.", "It should look premium."
    ]
    assert [s.strip() for _, _, s in split_sentences("Budget is Rs 25,000. Launch by 20 April 2026.")] == ["Budget is Rs 25,000.", "Launch by 20 April 2026."]
    assert [s.strip() for _, _, s in split_sentences("Email owner@pune-bakery.example or call 98765 43210. Thanks")] == [
        "Email owner@pune-bakery.example or call 98765 43210.", "Thanks"
    ]


def test_inspired_by_named_site_is_resolved():
    ambs = detect_ambiguities("Use a warm, minimal style inspired by kinfolk.com.")
    similar = [a for a in ambs if a.term == "inspired by"]
    assert similar and similar[0].resolved is True
    # Without a named reference it stays vague
    ambs2 = detect_ambiguities("Make it something similar to what we have now.")
    assert any(a.term.startswith("something similar") and not a.resolved for a in ambs2)


# ------------------------------------------------------------------ category-specific ambiguity resolution

def test_budget_figure_does_not_resolve_vague_timeline(settings):
    text = "My budget is around 50k and we need it quickly."
    ambs = detect_ambiguities(text)
    quickly = [a for a in ambs if a.term == "quickly"]
    assert quickly and quickly[0].resolved is False


def test_performance_measure_resolves_fast():
    assert all(a.resolved for a in detect_ambiguities("The app must load fast and support 5000 concurrent users.") if a.term == "fast")
    assert not all(a.resolved for a in detect_ambiguities("The app must be fast.") if a.term == "fast")


def test_vague_timeline_still_gets_a_question_when_timeline_mentioned(settings):
    text = "I need a modern website for my bakery with a menu and contact form. My budget is around 50k and we need it quickly."
    ext = make_extraction(
        project=RawProject(title="Bakery", project_type="business_website", objective="x", objective_quote=""),
        requirements=[req("R1", "Menu", "Show menu", "with a menu"), req("R2", "Contact form", "Contact form", "contact form")],
        budget=RawBudget(mentioned=True, amount_text="around 50k", amount_min=None, amount_max=50000, currency="INR", source_quote="My budget is around 50k"),
        timeline=RawTimeline(mentioned=True, deadline_text="quickly", source_quote="we need it quickly."),
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"], ext.open_questions)
    assert any("specific date" in q.question.lower() or "weeks" in q.question.lower() for q in qs)


# ------------------------------------------------------------------ project type correction

def test_ai_ecommerce_misclassification_corrected_for_gym_website(settings):
    text = "I own a gym called IronHouse. We want a website where members can book classes. We need online payments for memberships. Budget is Rs 80,000."
    ext = make_extraction(
        project=RawProject(title="Gym Website", project_type="ecommerce", project_type_reason="online payments", objective="Gym website.", objective_quote="a website where members can book classes"),
        requirements=[req("R1", "Class booking", "Members book classes", "members can book classes"), req("R2", "Membership payments", "Online payments", "online payments for memberships")],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert gaps["template_key"] == "business_website"
    # Booking is covered by confirmed scope; no cart/checkout blocker is requested
    keys = {m.key for m in gaps["missing_decisions"]}
    assert "cart_checkout" not in keys and "booking" not in keys


def test_portfolio_with_no_shop_exclusion_does_not_ask_about_selling():
    text = (
        "I am a wedding photographer and I need a clean portfolio website with a gallery, an about page and a contact form. "
        "No blog and no online shop. Budget is Rs 25,000 and I want it live by 20 April 2026."
    )
    ext = make_extraction(
        project=RawProject(title="Portfolio", project_type="business_website", objective="x", objective_quote=""),
        requirements=[req("R1", "Gallery", "Gallery", "a gallery"), req("R2", "Contact form", "Contact form", "a contact form")],
        exclusions=[{"title": "No online shop", "description": "No e-commerce or online shop", "source_quote": "no online shop"}],
        budget={"mentioned": True, "amount_text": "Rs 25,000", "amount_min": 25000, "amount_max": 25000, "currency": "INR", "source_quote": "Budget is Rs 25,000"},
        timeline={"mentioned": True, "deadline_text": "20 April 2026", "deadline_iso": "2026-04-20", "is_fixed": True, "source_quote": "live by 20 April 2026"},
    )
    from app.config import Settings
    from app.services.input_processor import process_input as pi
    p = pi(text, Settings(GEMINI_API_KEY="x", MIN_INPUT_CHARS=20))
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    keys = {m.key for m in gaps["missing_decisions"]}
    assert "online_selling" not in keys


def test_reservation_page_counts_as_booking_coverage():
    text = "Build a 6-page website for our restaurant with Home, Menu, Gallery, About, Reservations and Contact pages. Reservations should be sent to our email info@trattoria.example."
    ext = make_extraction(
        project=RawProject(title="Restaurant", project_type="business_website", objective="x", objective_quote=""),
        requirements=[req("R1", "Reservations page", "Reservations page", "Reservations and Contact pages")],
    )
    from app.config import Settings
    from app.services.input_processor import process_input as pi
    p = pi(text, Settings(GEMINI_API_KEY="x", MIN_INPUT_CHARS=20))
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert "booking" not in {m.key for m in gaps["missing_decisions"]}


# ------------------------------------------------------------------ contradiction linkage topic

def test_contradiction_not_linked_to_unrelated_requirement_in_same_sentence(settings):
    text = (
        "I want an online store for my clothing brand with customer accounts and login so shoppers can track orders. "
        "Actually we don't need user accounts or registration at all. We want it to look classy. Payment through UPI."
    )
    ext = make_extraction(
        project=RawProject(title="Clothing Store", project_type="ecommerce", objective="x", objective_quote=""),
        requirements=[
            req("R1", "Online store for clothing brand", "Build an online store for the clothing brand", "I want an online store for my clothing brand"),
            req("R4", "Customer accounts and order tracking", "Customers create accounts to track orders", "customer accounts and login so shoppers can track orders"),
        ],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    con = v.contradictions[0]
    assert con.id == "CON-1"
    r4 = next(r for r in v.unclear if r.id == "R4")
    r1 = next((r for r in v.unclear if r.id == "R1"), None)
    assert "contradiction" in r4.review_flags
    assert r1 is None or "contradiction" not in r1.review_flags


# ------------------------------------------------------------------ placeholder restoration in AI text

def test_placeholders_in_ai_authored_text_are_restored(settings):
    from app.services.evidence import restore_extraction_text
    text = "Build a restaurant website. Reservations should be sent to reservations@trattoria.example."
    p = process_input(text, settings)
    ext = make_extraction(open_questions=[{"question": "What fields are needed for the form sent to [EMAIL_1]?", "why": "Affects form design", "related_to": "R1"}])
    restored = restore_extraction_text(ext, p.mapping)
    assert restored.open_questions[0].question == "What fields are needed for the form sent to reservations@trattoria.example?"


# ------------------------------------------------------------------ AI ambiguity question quality

def test_ai_ambiguity_defers_to_specific_ai_open_question(settings):
    text = AI_TEXT
    ext = make_extraction(
        project=RawProject(title="Clinic AI Chatbot", project_type="ai_application", objective="x", objective_quote=""),
        requirements=[
            req("R5", "Patient privacy", "Handle health data privacy", "Patients may share health details so privacy is important.", category="legal_compliance", proposed="unclear"),
            req("R6", "High accuracy", "The AI must be accurate and should not make up answers.", "The AI must be accurate and should not make up answers.", category="non_functional", proposed="unclear"),
        ],
        ambiguities=[
            {"quote": "privacy is important", "term": "important", "why": "Needs specific compliance frameworks."},
            {"quote": "The AI must be accurate", "term": "accurate", "why": "Accuracy is qualitative."},
        ],
        open_questions=[
            {"question": "What specific privacy regulations or standards (e.g., HIPAA) must the chatbot comply with?", "why": "Affects architecture.", "related_to": "R5"},
            {"question": "How accurate must the AI answers be, and who reviews them?", "why": "Sets acceptance criteria.", "related_to": "R6"},
        ],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"], ext.open_questions)
    texts = " ".join(q.question.lower() for q in qs)
    # The AI's specific HIPAA question is kept; no generic "clarify 'important'" question is emitted
    assert "hipaa" in texts
    assert "what do you mean by 'important'" not in texts
    assert "clarify what you mean by 'important'" not in texts


def test_quote_status_final_classification_invariants(settings):
    """Confirmed requirements always have verified evidence after all fixes."""
    ext = make_extraction(
        project=RawProject(title="T", project_type="business_website", objective="x", objective_quote=""),
        requirements=[req("R1", "Menu", "Menu page", "with a menu", category="functional")],
    )
    p = process_input("I need a simple bakery website with a menu and contact form.", settings)
    v = validate_extraction(p, ext)
    for r in v.confirmed:
        assert r.final_classification == FinalClassification.CONFIRMED
        assert r.quote_status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED)


# ------------------------------------------------------------------ defects found in the 2026-12-21 live run

def test_payment_description_with_vendor_is_not_unsupported_addition(settings):
    """Live: 'Process monthly subscription payments via Razorpay' from the quote 'monthly subscription
    plans billed through Razorpay' was flagged unsupported_addition because the AI description used the
    word 'payments'/'checkout' while the request named Razorpay."""
    text = (
        "We are building a SaaS platform for event planners. It needs user signup with email and Google login, "
        "event dashboards, vendor management and monthly subscription plans billed through Razorpay. "
        "Teams can invite members with admin and member roles. We want a 14-day free trial."
    )
    ext = make_extraction(
        project=RawProject(title="Event SaaS", project_type="saas", objective="SaaS for event planners.", objective_quote="SaaS platform for event planners"),
        requirements=[
            req("R4", "Subscription billing", "Process monthly subscription payments via Razorpay.", "monthly subscription plans billed through Razorpay"),
        ],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    assert [r.id for r in v.confirmed] == ["R4"], [(r.id, r.review_flags) for r in v.unclear]


def test_generic_quote_cannot_confirm_a_requirement(settings):
    """Live: 'Provide a solution for the client's business' was confirmed from the quote 'for my business'."""
    text = "I need something modern and premium for my business. Make it fast, user-friendly and scalable."
    ext = make_extraction(
        project=RawProject(title="Business Website", project_type="business_website", objective="x", objective_quote="for my business"),
        requirements=[req("R1", "Business Solution", "Provide a solution for the client's business.", "for my business")],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    assert v.confirmed == []
    assert "unsupported_addition" in v.unclear[0].review_flags


def test_client_supplied_content_is_not_a_deliverable(settings):
    """Live: 'We will provide all text and photos' became a deliverable 'Client Provided Content'."""
    from app.services.brief_generator import build_deliverables
    text = "Build a 6-page website for our restaurant. We will provide all text and photos. Contact us at hello@example.com."
    ext = make_extraction(
        project=RawProject(title="Restaurant", project_type="business_website", objective="x", objective_quote="website for our restaurant"),
        requirements=[
            req("R1", "Website", "Build the restaurant website", "Build a 6-page website for our restaurant"),
            req("R2", "Client Provided Content", "Client will provide all text and photos.", "We will provide all text and photos.", category="content"),
        ],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    dels = build_deliverables(v.deliverables, v.confirmed, v.exclusions)
    titles = " ".join(d.title.lower() for d in dels)
    assert "content" not in titles and "text and photos" not in titles, [d.title for d in dels]
    assert any("website" in d.title.lower() for d in dels)


def test_inspired_by_without_named_reference_gets_specific_question(settings):
    """Live: 'Could you clarify what you mean by inspired by in the request?' was generic."""
    text = (
        "Build a 6-page website for our restaurant with Home, Menu, Gallery, About, Reservations and Contact pages. "
        "Use a warm colour palette inspired by rustic Italian trattorias. Launch by 1 February 2026, budget Rs 60,000 fixed."
    )
    ext = make_extraction(
        project=RawProject(title="Restaurant", project_type="business_website", objective="x", objective_quote="website for our restaurant"),
        requirements=[req("R1", "Website", "Build the restaurant website", "Build a 6-page website for our restaurant")],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"], ext.open_questions)
    texts = " ".join(q.question.lower() for q in qs)
    assert "clarify what you mean by 'inspired by'" not in texts
    inspiration_qs = [q for q in qs if "inspir" in q.question.lower()]
    assert len(inspiration_qs) == 1
    # The question names what to specify, not merely "clarify".
    assert "elements" in inspiration_qs[0].question.lower() or "which specific" in inspiration_qs[0].question.lower()


def test_ai_open_question_does_not_duplicate_rule_question_when_unlinked(settings):
    """Live: the AI's unlinked 'What is the exact calendar date for Diwali...' duplicated the rule
    engine's 'The request says Launch before Diwali. What exact calendar date...' question."""
    text = "I own a gym called IronHouse. We want a website where members can book classes and personal training sessions. It should look energetic and premium. We need online payments for memberships. Budget is Rs 80,000. Launch before Diwali."
    ext = make_extraction(
        project=RawProject(title="Gym", project_type="business_website", objective="x", objective_quote="website"),
        requirements=[req("R1", "Booking", "Members can book classes", "members can book classes")],
        timeline={"mentioned": True, "deadline_text": "before Diwali", "source_quote": "Launch before Diwali"},
        open_questions=[{"question": "What is the exact calendar date for Diwali in the target year to confirm the precise deadline?", "why": "Deadline.", "related_to": ""}],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"], ext.open_questions)
    diwali_qs = [q for q in qs if "diwali" in q.question.lower() and "date" in q.question.lower()]
    assert len(diwali_qs) == 1, [q.question for q in diwali_qs]


def test_unsupported_addition_question_has_no_double_period(settings):
    text = "I need a bakery website with a contact form."
    ext = make_extraction(
        project=RawProject(title="Bakery", project_type="business_website", objective="x", objective_quote="bakery website"),
        requirements=[req("R1", "Contact form", "Contact form with 12 custom fields and CRM integration with HubSpot", "contact form")],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"])
    r1_qs = [q for q in qs if "R1" in q.related_requirement_ids]
    assert r1_qs and ".." not in r1_qs[0].question


def test_verified_integration_not_covered_by_requirements_enters_confirmed_scope(settings):
    """Live: the client wrote 'Payment through UPI.' The model filed it only as an integration, so
    the confirmed scope omitted payments and the brief still asked which payment methods to accept."""
    text = (
        "I want an online store for my clothing brand with customer accounts and login so shoppers can track orders. "
        "Actually we don't need user accounts or registration at all. We want it to look classy. "
        "Payment through UPI. Delivery all over India."
    )
    ext = make_extraction(
        project=RawProject(title="Clothing Store", project_type="ecommerce", objective="Online store.", objective_quote="online store for my clothing brand"),
        requirements=[
            req("R1", "Online store", "Create an online store for the clothing brand", "I want an online store for my clothing brand", category="commerce"),
            req("R2", "Pan-India delivery", "Deliver orders all over India", "Delivery all over India."),
        ],
        integrations=[{"name": "UPI", "purpose": "Payment processing", "source_quote": "Payment through UPI."}],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    titles = " ".join(r.title.lower() for r in v.confirmed)
    assert "upi" in titles, [r.title for r in v.confirmed]
    upi = next(r for r in v.confirmed if "upi" in r.title.lower())
    assert upi.evidence and text[upi.evidence[0].start:upi.evidence[0].end] == "Payment through UPI."
    assert upi.source_quote == "Payment through UPI."


def test_integration_already_covered_is_not_duplicated(settings):
    text = "I want a yoga mobile app. Students pay for classes through Razorpay. Launch by 1 March 2026."
    ext = make_extraction(
        project=RawProject(title="Yoga App", project_type="mobile_app", objective="App.", objective_quote="yoga mobile app"),
        requirements=[req("R5", "Razorpay payments", "Pay for classes via Razorpay", "pay for classes through Razorpay", category="commerce")],
        integrations=[{"name": "Razorpay", "purpose": "Pay for classes", "source_quote": "pay for classes through Razorpay"}],
    )
    p = process_input(text, settings)
    v = validate_extraction(p, ext)
    assert len([r for r in v.confirmed if "razorpay" in r.title.lower()]) == 1


# ------------------------------------------------------------------ duplicate contradiction (2026-12-23)

BAKERY_PAYMENT_AND_ACCOUNTS_TEXT = (
    "Hi, I run a small bakery in Pune and I need a modern website for it. "
    "We want our menu, photos of cakes and a contact form. My budget is around 50k and we need it quickly. "
    "I want online payments and card payments, but customers should not be able to pay through the website. "
    "Customers should be able to create accounts and login, but we don't need user accounts at all."
)


def test_bakery_payment_and_account_contradictions_are_unique_through_pipeline(settings):
    """Production bug: the same online-payment contradiction was reported twice (CON-1 and CON-2)
    because 'online payments' and 'card payments' matched the payment rule in the same clause.
    The bakery request with conflicting payment AND customer-account requirements must yield one
    payment conflict and one accounts conflict — no duplicates — and both must be linked to questions."""
    import asyncio

    from app.services.pipeline import run_analysis

    ext = make_extraction(
        project=RawProject(
            title="Pune Bakery Website",
            project_type="business_website",
            objective="Website for a Pune bakery.",
            objective_quote="I need a modern website for it",
        ),
        requirements=[
            req("R1", "Menu and cake photos", "Show the menu and photos of cakes", "We want our menu, photos of cakes"),
            req("R2", "Contact form", "Allow visitors to send a contact form", "and a contact form"),
            req("R3", "Online payments", "Accept online payments on the website", "I want online payments and card payments"),
            req("R4", "Customer accounts", "Customers can create accounts and log in", "Customers should be able to create accounts and login"),
        ],
    )
    res = asyncio.run(run_analysis(BAKERY_PAYMENT_AND_ACCOUNTS_TEXT, settings, extractor=FakeExtractor(settings, ext)))

    titles = [c.title for c in res.contradictions]
    assert titles.count("Online payments requested but website payments ruled out") == 1, titles
    assert titles.count("Customer accounts requested but accounts ruled out") == 1, titles
    assert len(res.contradictions) == 2
    # Unique normalised conflict identity for every contradiction
    identities = {
        (
            _conflict_type_of(c, res.original_request),
            tuple(sorted(((c.evidence_a.start, c.evidence_a.end), (c.evidence_b.start, c.evidence_b.end)))),
        )
        for c in res.contradictions
    }
    assert len(identities) == len(res.contradictions)
    assert [c.id for c in res.contradictions] == ["CON-1", "CON-2"]
    # Both conflicts have a dedicated prioritised question
    contradiction_qs = [q for q in res.questions if q.kind == "contradiction"]
    assert len(contradiction_qs) >= 2
    assert all(q.priority.value in ("blocker", "high") for q in contradiction_qs)
