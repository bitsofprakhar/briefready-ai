"""Phase 5 & 6 tests: intelligence engine (templates) and question engine."""
from __future__ import annotations

from app.schemas.analysis import Priority
from app.schemas.extraction import RawExclusion, RawProject
from app.services import intelligence_engine
from app.services.input_processor import process_input
from app.services.question_engine import generate_questions
from app.services.validation_engine import validate_extraction
from tests.conftest import make_extraction, req


def _validated(text: str, extraction, settings):
    p = process_input(text, settings)
    return p, validate_extraction(p, extraction)


def test_templates_load_and_have_required_sections():
    tpls = intelligence_engine.load_templates()
    assert set(tpls) == {"business_website", "ecommerce", "mobile_app", "saas", "ai_application", "general_software"}
    for key, tpl in tpls.items():
        assert tpl["decisions"], key
        assert tpl["recommendations"], key
        for d in tpl["decisions"]:
            assert d["key"] and d["title"] and d["priority"] in ("blocker", "high", "medium"), (key, d)
            assert d.get("question"), (key, d["key"])


def test_portfolio_site_does_not_require_payment(settings):
    text = (
        "I am a wedding photographer and I need a portfolio website with a gallery of my best work, "
        "an about section and a contact form. Budget is 25,000 rupees and I want it live by 20 April 2026."
    )
    ext = make_extraction(
        project=RawProject(
            title="Photographer Portfolio", project_type="business_website",
            objective="Build a portfolio website to showcase photography.",
            objective_quote="I need a portfolio website",
        ),
        requirements=[
            req("R1", "Photo gallery", "Show a gallery of best work", "a gallery of my best work"),
            req("R2", "Contact form", "Add a contact form", "a contact form"),
        ],
        budget={"mentioned": True, "amount_text": "25,000 rupees", "amount_min": 25000, "amount_max": 25000, "currency": "INR", "source_quote": "Budget is 25,000 rupees"},
        timeline={"mentioned": True, "deadline_text": "20 April 2026", "deadline_iso": "2026-04-20", "is_fixed": False, "source_quote": "I want it live by 20 April 2026"},
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert gaps["template_key"] == "business_website"
    keys = {m.key for m in gaps["missing_decisions"]}
    # Payment / cart decisions must NOT be requested for a portfolio website
    assert "payment" not in keys and "cart_checkout" not in keys and "online_selling" not in keys
    # Budget & timeline were provided -> not missing
    assert "budget_range" not in keys and "timeline_deadline" not in keys
    # Content ownership is still undecided -> should be missing
    assert "content_provision" in keys


def test_ecommerce_missing_decisions_cover_core_store(settings):
    text = (
        "I want an online store to sell handmade candles. Customers can add products to cart and checkout. "
        "We need UPI and card payments through Razorpay. Shipping across India with tracking. "
        "Products should show out of stock when inventory is zero."
    )
    ext = make_extraction(
        project=RawProject(title="Candle Store", project_type="ecommerce", objective="Sell candles online.", objective_quote="online store to sell handmade candles"),
        requirements=[
            req("R1", "Cart and checkout", "Customers add to cart and checkout", "Customers can add products to cart and checkout"),
            req("R2", "Online payments", "Accept UPI and cards via Razorpay", "We need UPI and card payments through Razorpay"),
            req("R3", "Shipping", "Ship across India with tracking", "Shipping across India with tracking"),
            req("R4", "Inventory", "Show out of stock", "Products should show out of stock when inventory is zero"),
        ],
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert gaps["template_key"] == "ecommerce"
    keys = {m.key for m in gaps["missing_decisions"]}
    covered = set(gaps["covered_decision_keys"])
    # Covered by confirmed scope
    assert {"cart_checkout", "payment", "delivery_shipping", "inventory"} <= covered
    # Undecided decisions must remain missing
    assert "customer_accounts" in keys
    assert "admin_orders" in keys
    # Confirmations were given so budget/timeline are still missing
    assert "budget_range" in keys and "timeline_deadline" in keys
    # Missing decisions are ranked: blockers first
    priorities = [m.priority for m in gaps["missing_decisions"]]
    order = {Priority.BLOCKER: 0, Priority.HIGH: 1, Priority.MEDIUM: 2}
    assert priorities == sorted(priorities, key=lambda x: order[x])


def test_explicit_exclusion_removes_missing_decision(settings):
    text = (
        "I need an online store for my bakery with menu and orders. Customers will only order via WhatsApp; "
        "we don't want online payments or a shopping cart. We don't need customer accounts or login."
    )
    ext = make_extraction(
        project=RawProject(title="Bakery Orders", project_type="ecommerce", objective="Take bakery orders online.", objective_quote="online store for my bakery"),
        requirements=[req("R1", "Order via WhatsApp", "Orders go through WhatsApp", "Customers will only order via WhatsApp")],
        exclusions=[
            RawExclusion(title="Online payments", description="No online payments", source_quote="we don't want online payments or a shopping cart"),
            RawExclusion(title="Customer accounts", description="No accounts", source_quote="We don't need customer accounts or login"),
        ],
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    keys = {m.key for m in gaps["missing_decisions"]}
    assert "payment" not in keys
    assert "customer_accounts" not in keys
    assert "cart_checkout" not in keys


def test_mobile_app_template_applicability_and_recommendations_optional(settings):
    text = (
        "I want to build a mobile app for Android and iOS using Flutter. Users sign up with phone OTP and "
        "book yoga classes. They need push notifications for class reminders and pay via Razorpay."
    )
    ext = make_extraction(
        project=RawProject(title="Yoga Booking App", project_type="mobile_app", objective="A mobile app for booking yoga classes.", objective_quote="build a mobile app for Android and iOS"),
        requirements=[
            req("R0", "Cross-platform app", "Build with Flutter for Android and iOS", "mobile app for Android and iOS using Flutter"),
            req("R1", "Phone OTP login", "Users sign up with phone OTP", "Users sign up with phone OTP"),
            req("R2", "Class booking", "Book yoga classes", "book yoga classes"),
            req("R3", "Push notifications", "Reminders for classes", "push notifications for class reminders"),
            req("R4", "Payments", "Pay via Razorpay", "pay via Razorpay"),
        ],
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert gaps["template_key"] == "mobile_app"
    # Recommendations never enter missing decisions or confirmed scope
    assert all(r.id.startswith("REC-") for r in gaps["recommendations"])
    assert len(gaps["recommendations"]) > 0
    missing_keys = {m.key for m in gaps["missing_decisions"]}
    assert "platforms" not in missing_keys  # already stated (Android + iOS + Flutter)
    assert "authentication" not in missing_keys
    assert "notifications" not in missing_keys


def test_ai_wrong_project_type_corrected_by_signals(settings):
    text = (
        "I want an online store with cart, checkout, product catalogue, shipping, inventory and UPI payments. "
        "Products: handmade soaps."
    )
    ext = make_extraction(
        project=RawProject(title="Soap Store", project_type="business_website", objective="Sell soaps online.", objective_quote="online store with cart, checkout"),
        requirements=[req("R1", "Cart", "Cart and checkout", "cart, checkout")],
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    assert gaps["template_key"] == "ecommerce"


# ------------------------------------------------------------------ question engine

def test_questions_linked_deduplicated_and_prioritised(settings):
    text = (
        "I want a modern website for my gym with class booking. I want online payments but customers should not pay on the website. "
        "We need it quickly. Membership plans etc. should be shown."
    )
    ext = make_extraction(
        project=RawProject(title="Gym Website", project_type="business_website", objective="Gym website.", objective_quote="website for my gym"),
        requirements=[
            req("R1", "Modern design", "Modern looking design", "a modern website", category="design"),
            req("R2", "Class booking", "Members book classes online", "with class booking"),
        ],
        open_questions=[
            # Generic duplicate of an existing ambiguity question -> should be merged/deduped
            {"question": "What does 'modern' mean for the design? Please share reference websites.", "why": "Design direction is unclear.", "related_to": "R1"},
            # Generic filler -> should be dropped
            {"question": "Can you provide more details?", "why": "", "related_to": "overall"},
            # Unrelated question with no link -> dropped
            {"question": "Do you like pineapples on pizza?", "why": "", "related_to": ""},
        ],
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"], ext.open_questions)

    assert qs, "expected questions"
    # ids sequential and priority ordered
    order = {Priority.BLOCKER: 0, Priority.HIGH: 1, Priority.MEDIUM: 2}
    assert [q.id for q in qs] == [f"Q-{i}" for i in range(1, len(qs) + 1)]
    assert [order[q.priority] for q in qs] == sorted(order[q.priority] for q in qs)

    # Payment contradiction -> blocker question with both quotes
    pay_q = [q for q in qs if q.kind == "contradiction"]
    assert pay_q and pay_q[0].priority == Priority.BLOCKER
    assert "payment" in pay_q[0].question.lower() or "pay" in pay_q[0].question.lower()
    assert len(pay_q[0].source_quotes) == 2

    # No generic filler
    assert not any("more details" in q.question.lower() for q in qs)
    assert not any("pineapple" in q.question.lower() for q in qs)

    # No duplicate 'modern' questions
    modern_qs = [q for q in qs if "modern" in q.question.lower()]
    assert len(modern_qs) == 1

    # Every missing decision has a corresponding question
    md_ids = {m.id for m in gaps["missing_decisions"]}
    linked = {q.related_decision_id for q in qs if q.related_decision_id}
    assert md_ids <= linked

    # Each question explains why it matters
    assert all(len(q.why_it_matters) > 15 for q in qs)


def test_dedupe_similar_questions_keeps_one():
    from app.schemas.analysis import ClarificationQuestion
    from app.services.question_engine import _dedupe

    qs = [
        ClarificationQuestion(id="", priority=Priority.HIGH, kind="missing_decision",
                              question="What budget range have you set aside for this project?", why_it_matters="x", related_requirement_ids=["R1"]),
        ClarificationQuestion(id="", priority=Priority.MEDIUM, kind="open_question",
                              question="What budget range have you set aside for this project and what must it cover?", why_it_matters="x", related_requirement_ids=["R2"]),
    ]
    out = _dedupe(qs)
    assert len(out) == 1
    assert out[0].priority == Priority.HIGH
    assert set(out[0].related_requirement_ids) == {"R1", "R2"}


def test_unclear_requirement_without_ambiguity_gets_question(settings):
    text = "We want the website to feel calm and trustworthy. Also please add a contact form."
    ext = make_extraction(
        project=RawProject(title="Calm Site", project_type="business_website", objective="Website.", objective_quote="the website"),
        requirements=[
            req("R1", "Calm feeling", "The website should feel calm and trustworthy", "feel calm and trustworthy", category="design", proposed="unclear"),
        ],
    )
    p, v = _validated(text, ext, settings)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    qs = generate_questions(p, v, gaps["missing_decisions"])
    req_qs = [q for q in qs if "R1" in q.related_requirement_ids]
    assert req_qs, "unclear requirement must be linked to a question"
