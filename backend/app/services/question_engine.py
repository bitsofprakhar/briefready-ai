"""Phase 6 — Clarification question engine.

Generates specific, actionable questions linked to:
- unclear requirements (including rule-detected ambiguities),
- contradictions,
- missing decisions (template gaps + budget/timeline),
- verified AI open questions.

Ranks them Blocker / High / Medium, deduplicates semantically similar questions and
attaches an explanation of why each answer matters.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.schemas.analysis import (
    ClarificationQuestion,
    Contradiction,
    MissingDecision,
    Priority,
    Requirement,
)
from app.schemas.extraction import RawQuestion
from app.services.validation_engine import Ambiguity, ValidatedExtraction
from app.utils.text import content_tokens

_ORDER = {Priority.BLOCKER: 0, Priority.HIGH: 1, Priority.MEDIUM: 2}

# Pre-written specific questions for common rule-detected ambiguity terms.
_AMBIGUITY_QUESTIONS: dict[str, str] = {
    "modern": "What does 'modern' mean for this brand — can you share 2–3 reference websites or describe the visual style (minimal, bold, corporate, playful)?",
    "premium": "What should feel 'premium' — can you share examples of brands or websites whose look and tone you want to match?",
    "professional": "What does a 'professional' look mean to you — clean and corporate, bold and creative, or something else?",
    "clean": "When you say 'clean', do you mean a minimal layout, a limited colour palette, or less content on each page?",
    "attractive": "Can you share 2–3 websites you find attractive so we can align on the visual direction?",
    "sleek": "What specifically should look high-quality or impressive — can you point to a reference you like?",
    "minimal": "How minimal should the design be — for example, how many sections should the home page have?",
    "nice": "What would make the design feel 'great' to you? A reference site or two would help.",
    "user-friendly": "Who are the main users, and what are the 2–3 key tasks they must be able to complete easily?",
    "simple": "When you say 'simple', do you mean a simple visual design, a simple admin workflow, or fewer features?",
    "convenient": "Which workflow needs to be more convenient, and what does a good experience look like for it?",
    "fast": "What does 'fast' mean numerically — for example, pages loading in under 2 seconds, or search returning in under 500 ms?",
    "quickly": "What is the specific date or number of weeks by which this needs to be delivered?",
    "scalable": "How many users or visitors do you expect at launch, and what growth should the system handle in the first year?",
    "robust": "What reliability or security standard is required — for example, an uptime target, payment security, or handling personal data?",
    "optimized": "Which search terms or performance metrics should be optimised, and what does success look like?",
    "affordable": "What is the maximum budget you have in mind for this project?",
    "around": "Is the budget a firm ceiling? What is the maximum you can commit, and what must be included within it?",
    "within_budget": "What is the exact budget range available for this project?",
    "asap": "What is the earliest realistic launch date, and is there a specific event or reason driving the urgency?",
    "soon": "By which specific date do you need the project delivered?",
    "vague_duration": "What exact date would you like the project live, and is that date fixed?",
    "etc": "Can you list the exact features you want instead of 'etc.' so the scope is complete?",
    "some": "How many pages/features/products are needed, or can you give a specific list?",
    "similar": "Which exact website or product are you referring to, and what should be copied or adapted from it?",
    "inspired by": "Which exact website, brand or place are you drawing inspiration from, and which specific elements (colours, typography, layout, mood) should be carried into this project?",
    "maybe": "Is this something you definitely want included in the first version, or is it optional?",
}

_AMBIGUITY_PRIORITY: dict[str, Priority] = {
    "cost": Priority.HIGH,
    "time": Priority.HIGH,
    "scope": Priority.HIGH,
    "design": Priority.MEDIUM,
    "usability": Priority.MEDIUM,
    "performance": Priority.MEDIUM,
}

_AMBIGUITY_WHY: dict[str, str] = {
    "design": "Design direction is subjective; without references or specifics, revisions and scope disputes are likely.",
    "usability": "Usability expectations are undefined; the target users and key tasks decide the interface and flows.",
    "performance": "Performance targets must be measurable to be designed, built and tested against.",
    "time": "A vague timeline cannot be planned or priced reliably and risks delivery disputes.",
    "cost": "Without a firm figure the scope cannot be matched to the budget.",
    "scope": "Open-ended wording hides undefined work that can expand scope after the estimate.",
}


def _norm_question(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", q.lower()).strip()


def _similarity(a: str, b: str) -> float:
    ta, tb = set(content_tokens(a)), set(content_tokens(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


# Scaffolding words that appear in almost every question and say nothing about its topic.
_QUESTION_STOP = {
    "want", "share", "examples", "example", "describe", "mean", "means", "specific", "exact",
    "please", "could", "clarify", "request", "says", "look", "tone", "brand", "brands", "would",
    "make", "feel", "give", "tell", "confirm", "include", "need", "needs", "should", "what",
    "which", "when", "where", "who", "how", "why", "does", "this", "that", "your", "their",
    "there", "about", "with", "from", "into", "have", "been", "will", "they", "them", "more",
    "most", "much", "many", "some", "such", "very", "just", "like", "also", "only", "other",
}


def _topic_tokens(text: str) -> set[str]:
    return {t for t in content_tokens(text) if t not in _QUESTION_STOP}


def _topic_similarity(a: str, b: str) -> float:
    ta, tb = _topic_tokens(a), _topic_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _quote_list(terms: list[str]) -> str:
    quoted = [f"'{t}'" for t in terms]
    if len(quoted) == 1:
        return quoted[0]
    return ", ".join(quoted[:-1]) + f" and {quoted[-1]}"


def _grouped_question(category: str, terms: list[str]) -> str:
    """Build one specific question for a group of vague terms (e.g. 'modern' + 'premium')."""
    unique = list(dict.fromkeys(t.strip() for t in terms if t and t.strip()))
    if len(unique) == 1:
        curated = _AMBIGUITY_QUESTIONS.get(unique[0].lower())
        if curated:
            return curated
    listed = _quote_list(unique)
    if category == "design":
        verb = "does" if len(unique) == 1 else "do"
        return (
            f"What {verb} {listed} mean for this brand — can you share 2–3 reference websites or describe the visual style you want "
            f"(for example minimal, bold, corporate or playful)?"
        )
    if category == "usability":
        return (
            f"When you say {listed}, who are the main users and which 2–3 tasks must they be able to complete easily?"
        )
    if category == "performance":
        return (
            f"What measurable targets should {listed} meet — for example page load time, response time, number of concurrent users "
            f"or expected growth in the first year?"
        )
    if category == "time":
        return "What is the specific date or number of weeks by which this needs to be delivered, and is that date fixed?"
    if category == "cost":
        return "Is this budget a firm ceiling? What is the maximum you can commit, and what must it include?"
    if category == "scope":
        return (
            f"When you say {listed}, which exact features, pages or examples do you mean? Listing them removes "
            f"the open-ended wording so the scope can be priced."
        )
    return f"What specifically should {listed} refer to for this project — which features, pages or outcomes do you have in mind?"


# Decision intents: two questions worded very differently still ask for the same decision when
# both match the same intent. Patterns are deliberately specific (required terms per intent) so
# questions that merely share a keyword are NOT merged.
_INTENT_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "backend_database": [
        re.compile(r"(?i)\bbackend\b"),
        re.compile(r"(?i)\bdatabase\b"),
        re.compile(r"(?i)\bdata\s+storage\b"),
        re.compile(r"(?i)\bapi\b"),
        re.compile(r"(?i)\b(?:need|require|have|build|host|develop|set\s*up)\b[^.?!]{0,40}\bserver\b"),
        re.compile(r"(?i)\bserver\b[^.?!]{0,30}\b(?:backend|database|host|data)\b"),
    ],
    "app_store_accounts": [
        re.compile(r"(?i)\bdeveloper\s+accounts?\b"),
        re.compile(r"(?i)\b(?:google\s+play|play\s+store)\b[^.?!]{0,30}\b(?:apple|ios|app\s+store)\b"),
        re.compile(r"(?i)\b(?:apple|ios|app\s+store)\b[^.?!]{0,30}\b(?:google\s+play|play\s+store)\b"),
        re.compile(r"(?i)\bstore\s+listing\b"),
        re.compile(r"(?i)\b(?:app\s+store|play\s+store|store)\s+submission\b"),
        re.compile(r"(?i)\b(?:submit|publish|publishing)\b[^.?!]{0,40}\b(?:play\s+store|app\s+store|store)\b"),
    ],
    "budget": [
        re.compile(r"(?i)\bbudget\b"),
        re.compile(r"(?i)\b(?:how\s+much|price|cost|quote|spend|invest|afford)\b"),
    ],
    "timeline": [
        re.compile(r"(?i)\b(?:deadline|timeline|launch\s+date|delivery\s+date|go\s+live)\b"),
        re.compile(r"(?i)\b(?:when|by\s+which\s+date|what\s+date|how\s+soon)\b[^.?!]{0,35}\b(?:launch|deliver|live|ready|complete|finish)\b"),
        re.compile(r"(?i)\b(?:launch|deliver|go\s+live|complete|finish)\b[^.?!]{0,25}\b(?:by\s+which|what\s+date|when)\b"),
    ],
    "accounts_login": [
        re.compile(r"(?i)\b(?:user|users|customer|customers)\s+accounts?\b"),
        re.compile(r"(?i)\b(?:sign\s*in|sign\s*up|log\s*in|login|registration|phone\s+otp|guest\s+checkout)\b"),
    ],
    "payments": [
        re.compile(r"(?i)\b(?:online\s+payments?|payment\s+gateway|payment\s+methods?|accept(?:ing)?\s+payments?|pay\s+(?:online|through|inside|via))\b"),
        re.compile(r"(?i)\b(?:razorpay|stripe|paypal|upi|in-app\s+(?:purchase|billing)|play\s*/?\s*app\s+store\s+billing)\b"),
    ],
    "design_direction": [
        re.compile(r"(?i)\b(?:modern|premium|professional|clean|sleek|minimal(?:ist)?|attractive|visual\s+(?:style|direction)|look\s+and\s+feel|brand\s+(?:style|look))\b"),
        re.compile(r"(?i)\b(?:reference\s+(?:websites?|sites?|brands?)|design\s+(?:direction|style|references?))\b"),
    ],
    "content_provision": [
        re.compile(r"(?i)\b(?:provide|supply|write|copywriting)\b[^.?!]{0,35}\b(?:text|content|copy|photos?|images?|logo)\b"),
        re.compile(r"(?i)\b(?:text|content|photos?|images?|logo)\b[^.?!]{0,25}\b(?:provide|supply|included|part\s+of\s+the\s+project)\b"),
    ],
    "pages_structure": [
        re.compile(r"(?i)\bwhich\s+pages\b|\bpages\s+(?:should|and\s+site\s+structure|to\s+include)\b"),
    ],
    "domain_hosting": [
        re.compile(r"(?i)\bdomain\b[^.?!]{0,30}\bhosting\b|\bhosting\b[^.?!]{0,30}\bdomain\b"),
        re.compile(r"(?i)\b(?:own|buy|purchase|set\s*up)\b[^.?!]{0,25}\b(?:domain|hosting)\b"),
    ],
    "notifications": [
        re.compile(r"(?i)\b(?:push\s+notifications?|notifications?|sms\s+alerts?|email\s+alerts?)\b"),
    ],
    "booking": [
        re.compile(r"(?i)\b(?:bookings?|appointments?|reservations?|time\s+slots?)\b"),
    ],
    "admin_maintenance": [
        re.compile(r"(?i)\b(?:admin\s+panel|dashboard\s+to\s+manage|who\s+will\s+manage|who\s+will\s+maintain|maintenance|after\s+launch|os\s+updates|support\s+plan)\b"),
    ],
    "seo": [
        re.compile(r"(?i)\b(?:seo|search\s+(?:visibility|terms)|google\s+search|rank\s+for)\b"),
    ],
}

# Curated, plain-language wording used when two overlapping questions are consolidated into one.
_INTENT_CANONICAL_QUESTION: dict[str, str] = {
    "backend_database": (
        "Do you already have a backend and database, or should their development and setup be included in the project?"
    ),
}


def _decision_intent(question: str, decision_key: str = "", decision_title: str = "") -> str:
    """Canonical decision a question is asking about (empty when no known intent matches)."""
    key = (decision_key or "").strip().lower()
    if key in ("backend_data", "backend", "database", "api"):
        return "backend_database"
    if key in ("app_store", "app_store_accounts", "store_publishing"):
        return "app_store_accounts"
    if key in ("budget_range", "budget"):
        return "budget"
    if key in ("timeline_deadline", "timeline"):
        return "timeline"
    if key in ("authentication", "accounts_login", "customer_accounts", "user_accounts"):
        return "accounts_login"
    if key in ("payment", "in_app_payments", "billing"):
        return "payments"
    if key in ("content_provision",):
        return "content_provision"
    if key in ("pages_structure",):
        return "pages_structure"
    if key in ("domain_hosting",):
        return "domain_hosting"
    if key in ("notifications",):
        return "notifications"
    if key in ("booking",):
        return "booking"
    if key in ("maintenance", "maintenance_plan", "admin_backoffice", "admin_orders"):
        return "admin_maintenance"
    if key in ("seo",):
        return "seo"
    text = f"{question or ''} {decision_title or ''}"
    # app_store_accounts before payments/accounts: "Play/App Store billing account" is payments.
    if any(p.search(text) for p in _INTENT_PATTERNS["app_store_accounts"]):
        return "app_store_accounts"
    for intent in (
        "backend_database", "budget", "timeline", "accounts_login", "payments",
        "design_direction", "content_provision", "pages_structure", "domain_hosting",
        "notifications", "booking", "admin_maintenance", "seo",
    ):
        if any(p.search(text) for p in _INTENT_PATTERNS[intent]):
            return intent
    return ""


def _merge_question(k: ClarificationQuestion, q: ClarificationQuestion) -> None:
    """Fold q into k, keeping k's priority/wording and preserving all distinct links and evidence."""
    if not k.related_decision_id and q.related_decision_id:
        k.related_decision_id = q.related_decision_id
    for rid in q.related_requirement_ids:
        if rid not in k.related_requirement_ids:
            k.related_requirement_ids.append(rid)
    for sq in q.source_quotes:
        if sq not in k.source_quotes:
            k.source_quotes.append(sq)
    # Preserve a distinct explanation only when it adds something the primary does not say.
    if q.why_it_matters and q.why_it_matters.strip().lower() not in k.why_it_matters.lower() and len(k.why_it_matters) < 600:
        k.why_it_matters = f"{k.why_it_matters.rstrip()} {q.why_it_matters.strip()}".strip()


def _dedupe(
    questions: list[ClarificationQuestion],
    threshold: float = 0.6,
    decision_key_by_id: dict[str, str] | None = None,
    decision_title_by_id: dict[str, str] | None = None,
) -> list[ClarificationQuestion]:
    """Keep the highest-priority question when two ask the same thing; merge links and evidence.

    Two questions are treated as duplicates when:
    - they carry the same related decision identifier (or map to the same decision intent), e.g.
      "Do you need a backend?" and "Who will develop the backend and database?" consolidate into
      one backend/database question; or
    - their normalized text is identical or their topic tokens overlap heavily.
    A contradiction question is never merged into a non-contradiction question, and two questions
    that only share incidental keywords (different intents) stay separate.
    """
    decision_key_by_id = decision_key_by_id or {}
    decision_title_by_id = decision_title_by_id or {}
    ordered = sorted(questions, key=lambda q: (_ORDER[q.priority], 0 if q.kind == "contradiction" else 1))
    kept: list[ClarificationQuestion] = []
    kept_intents: list[str] = []
    for q in ordered:
        nq = _norm_question(q.question)
        q_intent = _decision_intent(
            q.question,
            decision_key_by_id.get(q.related_decision_id, ""),
            decision_title_by_id.get(q.related_decision_id, ""),
        )
        merged = False
        for idx, k in enumerate(kept):
            same_text = nq == _norm_question(k.question)
            same_decision = bool(q.related_decision_id) and q.related_decision_id == k.related_decision_id
            same_intent = bool(q_intent) and q_intent == kept_intents[idx]
            similar_text = _similarity(q.question, k.question) >= threshold or _topic_similarity(q.question, k.question) >= 0.6
            if not (same_text or same_decision or same_intent or similar_text):
                continue
            # Do not merge a contradiction question into a non-contradiction question.
            if q.kind == "contradiction" and k.kind != "contradiction":
                continue
            _merge_question(k, q)
            if same_intent and q_intent in _INTENT_CANONICAL_QUESTION:
                k.question = _INTENT_CANONICAL_QUESTION[q_intent]
            merged = True
            break
        if not merged:
            kept.append(q)
            kept_intents.append(q_intent)
    return kept


def generate_questions(
    processed,
    validated: ValidatedExtraction,
    missing_decisions: list[MissingDecision],
    raw_open_questions: Iterable[RawQuestion] = (),
) -> list[ClarificationQuestion]:
    """Build the ranked, deduplicated clarification question list."""
    questions: list[ClarificationQuestion] = []

    # ------------------------------------------------------------------ 1. Contradictions
    for con in validated.contradictions:
        priority = con.severity if isinstance(con.severity, Priority) else Priority.HIGH
        q_text = _contradiction_question(con)
        questions.append(
            ClarificationQuestion(
                id="",
                priority=priority,
                kind="contradiction",
                question=q_text,
                why_it_matters="The two statements conflict; until the client chooses one, the scope cannot be confirmed and the estimate could be wrong.",
                related_requirement_ids=list(con.related_requirement_ids),
                source_quotes=[con.quote_a, con.quote_b],
            )
        )

    # ------------------------------------------------------------------ 2. Missing decisions
    for md in missing_decisions:
        questions.append(
            ClarificationQuestion(
                id="",
                priority=md.priority,
                kind="missing_decision",
                question=md.suggested_question,
                why_it_matters=md.why_it_matters,
                related_requirement_ids=list(md.related_requirement_ids),
                related_decision_id=md.id,
            )
        )

    # ------------------------------------------------------------------ 3. Rule-detected ambiguities
    attached_terms: set[tuple[str, int]] = set()
    # AI-authored open questions linked to requirements: when an AI-detected ambiguity (e.g. a
    # subjective word like "important" or "accurate") belongs to a requirement that the AI already
    # asked a specific question about, prefer that question over a generic "what do you mean" line.
    ai_question_req_ids: set[str] = set()
    for raw in raw_open_questions:
        ref = (raw.related_to or "").strip()
        m = re.search(r"\b(R\d+)\b", ref)
        if m and len(raw.question.strip()) >= 20:
            ai_question_req_ids.add(m.group(1))

    def _attach_to_decision(q_obj: ClarificationQuestion, amb: Ambiguity) -> None:
        for rid in amb.requirement_ids:
            if rid not in q_obj.related_requirement_ids:
                q_obj.related_requirement_ids.append(rid)
        if amb.quote and amb.quote not in q_obj.source_quotes:
            q_obj.source_quotes.append(amb.quote)

    # 3a. Time / cost ambiguities are folded into the existing missing-decision question when one exists.
    pending: list[Ambiguity] = []
    for amb in validated.ambiguities:
        if amb.resolved:
            continue
        if amb.category == "time":
            timeline_q = next((q for q in questions if q.kind == "missing_decision" and "timeline" in q.related_decision_id.lower()), None)
            if timeline_q is None:
                timeline_q = next((q for q in questions if q.kind == "missing_decision" and "timeline" in q.question.lower()), None)
            if timeline_q is not None:
                _attach_to_decision(timeline_q, amb)
                continue
        if amb.category == "cost" and amb.term.lower() in ("around", "affordable", "within_budget", "approximate budget"):
            budget_q = next((q for q in questions if q.kind == "missing_decision" and q.related_decision_id and "budget" in q.related_decision_id.lower()), None)
            if budget_q is None:
                budget_q = next((q for q in questions if q.kind == "missing_decision" and q.related_decision_id and "budget" in q.question.lower()), None)
            if budget_q is not None:
                _attach_to_decision(budget_q, amb)
                continue
        pending.append(amb)

    # 3b. Group the remaining ambiguities into semantically single questions:
    #     - design / usability / performance / time / cost: all vague terms of the same category are
    #       one decision (e.g. "modern" and "premium" -> one visual-direction question);
    #     - scope wording ("etc.", "maybe"): grouped when in the same sentence;
    #     - AI-sourced ambiguities: kept individually (they carry the AI's own specific question).
    groups: dict[str, list[Ambiguity]] = {}
    order: list[str] = []
    deferred_req_ids: set[str] = set()
    for amb in pending:
        if amb.source == "ai":
            key = f"ai:{amb.id}"
        elif amb.category in ("design", "usability", "performance", "time", "cost"):
            key = f"cat:{amb.category}"
        else:
            key = f"scope:{amb.evidence.start}:{amb.evidence.end}"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(amb)

    for key in order:
        items = groups[key]
        first = items[0]
        category = first.category
        terms = list(dict.fromkeys(a.term.strip() for a in items if a.term.strip()))
        req_ids: list[str] = []
        for a in items:
            for rid in a.requirement_ids:
                if rid not in req_ids:
                    req_ids.append(rid)
        quotes = list(dict.fromkeys(a.quote for a in items if a.quote))

        if first.source == "ai":
            curated = _AMBIGUITY_QUESTIONS.get(_amb_key(first))
            if curated is None and first.requirement_ids and all(rid in ai_question_req_ids for rid in first.requirement_ids):
                # The AI's own linked, more specific question is kept instead; mark these
                # requirements as covered so no generic requirement-level question is added.
                deferred_req_ids.update(first.requirement_ids)
                continue
            if curated:
                q_text = curated
            else:
                q_text = f"The request says “{first.quote.strip()}” — what specific standard should “{first.term}” meet so it can be accepted at delivery?"
            priority = _AMBIGUITY_PRIORITY.get(category, Priority.MEDIUM)
            why = first.why if first.why else (_AMBIGUITY_WHY.get(category) or "The wording leaves a decision open.")
        else:
            q_text = _grouped_question(category, terms)
            priority = _AMBIGUITY_PRIORITY.get(category, Priority.MEDIUM)
            why = _AMBIGUITY_WHY.get(category) or first.why or "The wording leaves a decision open."
            if len(terms) > 1 and category == "design":
                why = "Design direction is subjective; the terms " + _quote_list(terms) + " are answered by one visual reference, so they are asked together to avoid separate rounds of revision."

        questions.append(
            ClarificationQuestion(
                id="",
                priority=priority,
                kind="unclear_requirement",
                question=q_text,
                why_it_matters=why,
                related_requirement_ids=list(req_ids),
                source_quotes=quotes,
            )
        )
        for rid in req_ids:
            attached_terms.add((rid, 0))

    # ------------------------------------------------------------------ 4. Unclear requirements
    linked_req_ids = {rid for q in questions for rid in q.related_requirement_ids}
    covered_req_ids = linked_req_ids | deferred_req_ids
    for req in validated.unclear:
        if req.id in covered_req_ids:
            continue
        q_text, priority, why = _requirement_question(req)
        questions.append(
            ClarificationQuestion(
                id="",
                priority=priority,
                kind="unclear_requirement",
                question=q_text,
                why_it_matters=why,
                related_requirement_ids=[req.id],
                source_quotes=[req.source_quote] if req.source_quote else [],
            )
        )

    # ------------------------------------------------------------------ 5. AI open questions (verified-related only)
    for raw in raw_open_questions:
        q_text = raw.question.strip()
        if not q_text or len(q_text) < 12:
            continue
        # Only keep when the AI linked it to an existing requirement/decision or when it is specific
        related: list[str] = []
        related_decision = ""
        ref = (raw.related_to or "").strip()
        if ref:
            m = re.search(r"\b(R\d+)\b", ref)
            if m and any(r.id == m.group(1) for r in validated.unclear + validated.confirmed):
                related.append(m.group(1))
            for md in missing_decisions:
                if md.key.lower() == ref.lower() or md.title.lower() == ref.lower():
                    related_decision = md.id
        # Skip if the referenced requirement or decision already has a question from rules.
        if related and all(rid in linked_req_ids for rid in related):
            continue
        if related_decision and any(q.related_decision_id == related_decision for q in questions):
            continue
        # Skip if the AI question merely rephrases a vague term we already asked about.
        q_lower = q_text.lower()
        if any(a.term.lower() in q_lower for a in validated.ambiguities if not a.resolved and a.term.lower() in _AMBIGUITY_QUESTIONS):
            continue
        if not related and not related_decision:
            # Keep only if it shares meaningful vocabulary with a confirmed/unclear requirement
            if not any(_similarity(q_text, f"{r.title} {r.description}") > 0.25 for r in validated.unclear + validated.confirmed):
                continue
            # ...and does not merely re-ask a question that a rule-generated question already covers
            # (e.g. the AI asking "what exact calendar date for Diwali?" when the rule engine already
            # asks for the exact calendar date of the event-anchored deadline).
            ai_topic = _topic_tokens(q_text)
            if any(len(ai_topic & _topic_tokens(q.question)) >= 2 for q in questions):
                continue
        priority = Priority.MEDIUM
        if related_decision:
            md = next((d for d in missing_decisions if d.id == related_decision), None)
            if md:
                priority = md.priority
        elif related:
            req = next((r for r in validated.unclear if r.id == related[0]), None)
            if req and ("contradiction" in req.review_flags or "negated_statement_as_requirement" in req.review_flags):
                priority = Priority.HIGH
        questions.append(
            ClarificationQuestion(
                id="",
                priority=priority,
                kind="open_question",
                question=q_text,
                why_it_matters=raw.why.strip() or "The answer changes how this requirement is scoped and built.",
                related_requirement_ids=related,
                related_decision_id=related_decision,
                source_quotes=[],
            )
        )

    # ------------------------------------------------------------------ Dedupe + rank + id
    decision_key_by_id = {m.id: m.key for m in missing_decisions}
    decision_title_by_id = {m.id: m.title for m in missing_decisions}
    questions = _dedupe(
        questions,
        decision_key_by_id=decision_key_by_id,
        decision_title_by_id=decision_title_by_id,
    )
    # Stable sort by priority; within a priority: contradiction > missing > unclear > open
    kind_order = {"contradiction": 0, "missing_decision": 1, "unclear_requirement": 2, "open_question": 3}
    questions.sort(key=lambda q: (_ORDER[q.priority], kind_order[q.kind]))
    for i, q in enumerate(questions, 1):
        q.id = f"Q-{i}"
    return questions


def _amb_key(amb: Ambiguity) -> str:
    t = amb.term.strip().lower()
    for key in _AMBIGUITY_QUESTIONS:
        if t == key or (len(key) > 3 and key in t) or (len(t) > 3 and t in key):
            return key
    return t


def _contradiction_question(con: Contradiction) -> str:
    title = con.title.lower()
    if "payment" in title:
        return "Should customers complete payments through the website, or only submit orders (e.g. via WhatsApp) and pay outside the website?"
    if "account" in title:
        return "Do customers need their own accounts and login, or should ordering work without registration (guest checkout)?"
    if "deadline" in title or "urgent" in title:
        return "Is there a fixed launch deadline, or is the timeline genuinely flexible? If fixed, what is the exact date?"
    if "website" in title:
        return "Do you want a website built, or is a website not needed? What should the deliverable be instead?"
    if "mobile app" in title or "app ruled out" in title:
        return "Do you want a mobile app as part of this project, or should it be excluded from scope?"
    return f"The request says both \"{con.quote_a[:90]}\" and \"{con.quote_b[:90]}\". Which of these is correct?"


def _requirement_question(req: Requirement) -> tuple[str, Priority, str]:
    flags = set(req.review_flags)
    # Synthesized entries for unresolved vague wording / event-anchored deadlines.
    if "vague_wording" in flags and req.ambiguity_terms:
        cat = {"design": "design", "non_functional": "non_functional", "commerce": "cost"}.get(req.category, "other")
        if "event_anchored_deadline" in flags:
            quote = (req.source_quote or "").strip().rstrip(".!?;")
            return (
                f"The request says \"{quote}\". What exact calendar date should the project be delivered by?",
                Priority.HIGH,
                "An event-anchored deadline is not a date; the exact date decides sequencing and whether the scope fits the time available.",
            )
        if req.category == "design":
            return (_grouped_question("design", req.ambiguity_terms), Priority.MEDIUM, _AMBIGUITY_WHY["design"])
        if req.category == "commerce" or "budget" in req.title.lower():
            return (_grouped_question("cost", req.ambiguity_terms), Priority.HIGH, _AMBIGUITY_WHY["cost"])
        if "deadline" in req.title.lower() or "timeline" in req.title.lower():
            return (_grouped_question("time", req.ambiguity_terms), Priority.HIGH, _AMBIGUITY_WHY["time"])
        if req.category == "non_functional":
            # usability / performance / vague timeline: pick by the wording
            if any(t.lower() in ("quickly", "asap", "soon", "urgent", "urgently", "immediately", "vague deadline") for t in req.ambiguity_terms):
                return (_grouped_question("time", req.ambiguity_terms), Priority.HIGH, _AMBIGUITY_WHY["time"])
            if any(t.lower() in ("scalable", "robust", "fast", "optimized") for t in req.ambiguity_terms):
                return (_grouped_question("performance", req.ambiguity_terms), Priority.MEDIUM, _AMBIGUITY_WHY["performance"])
            return (_grouped_question("usability", req.ambiguity_terms), Priority.MEDIUM, _AMBIGUITY_WHY["usability"])
        return (_grouped_question(cat, req.ambiguity_terms), Priority.MEDIUM, "Open-ended wording hides undefined work that can expand scope after the estimate.")
    if "negated_statement_as_requirement" in flags:
        return (
            f"The request says \"{req.source_quote[:140]}\". Should this be treated as something to exclude from scope, or did you mean the opposite?",
            Priority.HIGH,
            "A negated statement cannot be treated as in-scope functionality until the client confirms what they actually want.",
        )
    if "contradiction" in flags:
        return (
            f"Regarding \"{req.title}\": the request contains conflicting statements. Which behaviour should the project follow?",
            Priority.BLOCKER,
            "The requirement conflicts with another statement in the request, so it cannot be scoped reliably.",
        )
    if "quote_fabricated" in flags or "quote_partial" in flags or "no_evidence" in flags:
        return (
            f"Is \"{req.title}\" actually required? The request does not clearly state it ({req.description[:100]}).",
            Priority.HIGH,
            "This item was inferred rather than stated by the client, so it must be confirmed before entering scope.",
        )
    if "unsupported_addition" in flags or "numeric_not_in_evidence" in flags:
        desc = req.description.strip().rstrip(".!? ")
        quote = (req.source_quote or "").strip().rstrip(".!? ")
        if desc and quote:
            return (
                f"You wrote “{quote}”. Should this also include: {desc}? If not, what exactly should it cover?",
                Priority.HIGH,
                "The AI's interpretation added details that are not in the client's own words and need confirmation.",
            )
        return (
            f"To confirm \"{req.title}\": should it include: {desc}? If not, what exactly should it cover?",
            Priority.HIGH,
            "The AI's interpretation added details that are not in the client's own words and need confirmation.",
        )
    if req.is_inferred or req.proposed_classification == "assumption":
        return (
            f"The request does not explicitly mention \"{req.title}\". Is this needed for the first version?",
            Priority.MEDIUM,
            "This item is an assumption; including or excluding it changes scope and cost.",
        )
    return (
        f"Can you confirm what \"{req.title}\" should include? The request says \"{(req.source_quote or req.description)[:120]}\", which leaves room for interpretation.",
        Priority.MEDIUM,
        "The requirement is stated but not specific enough to build and estimate confidently.",
    )
