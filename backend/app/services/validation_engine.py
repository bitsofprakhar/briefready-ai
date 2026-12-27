"""Phase 4 — Deterministic requirement validation engine.

"AI proposes. Code verifies."

Takes the model's proposed ExtractionResult and the original request, then:
1. Evidence verification — every quote must exist in the original request; positions recorded.
2. Interpretation validation — numbers, negations, budgets, deadlines, unsupported additions,
   conflicting constraints.
3. Ambiguity detection — rule-based scan for vague wording, kept unclear unless context
   provides a concrete measure or reference.
4. Contradiction detection — basic rule-based conflicts plus verified model-proposed ones.
5. Final classification — confirmed / unclear; unsupported claims never become confirmed.

Limitations (documented honestly): rule-based checks are pattern-based. They catch common
cases (numbers, negation words, a fixed set of conflict patterns, a curated vague-term
lexicon) and are not a full semantic theorem-prover over natural language.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from app.schemas.analysis import (
    BudgetInfo,
    Constraint,
    Contradiction,
    EvidenceSpan,
    Exclusion,
    FinalClassification,
    Integration,
    Preference,
    Priority,
    ProjectInfo,
    QuoteStatus,
    Requirement,
    TimelineInfo,
    ValidationWarning,
)
from app.schemas.extraction import ExtractionResult, RawRequirement
from app.services import lexicons
from app.services.evidence import annotate_span, locate_quote_in_sources
from app.services.input_processor import ProcessedInput, ProcessedSource, processed_input_to_source
from app.utils.text import content_tokens, normalize_ws, split_sentences

PROJECT_TYPE_LABELS = {
    "business_website": "Business website",
    "ecommerce": "E-commerce store",
    "mobile_app": "Mobile application",
    "saas": "SaaS product",
    "ai_application": "AI application",
    "general_software": "General software",
}

_NUMBER_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lac|crore|cr|thousand|million|m)?\b", re.IGNORECASE)
_UNIT_MULT = {"k": 1_000, "thousand": 1_000, "lakh": 100_000, "lac": 100_000, "crore": 10_000_000, "cr": 10_000_000, "m": 1_000_000, "million": 1_000_000}
_MONTHS = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]


@dataclass
class Ambiguity:
    id: str
    term: str
    category: str
    quote: str
    evidence: EvidenceSpan          # sentence-level span (for highlighting)
    term_span: EvidenceSpan         # the vague term itself
    why: str
    question: str
    resolved: bool = False
    requirement_ids: list[str] = field(default_factory=list)
    source: str = "rules"
    source_id: str = ""
    source_label: str = ""
    source_kind: str = ""


@dataclass
class ValidatedDeliverable:
    title: str
    description: str
    source_quote: str
    quote_status: QuoteStatus
    evidence: list[EvidenceSpan] = field(default_factory=list)
    source_id: str = ""
    source_label: str = ""


@dataclass
class ValidatedExtraction:
    project: ProjectInfo
    confirmed: list[Requirement]
    unclear: list[Requirement]
    exclusions: list[Exclusion]
    preferences: list[Preference]
    budget: BudgetInfo
    timeline: TimelineInfo
    integrations: list[Integration]
    constraints: list[Constraint]
    contradictions: list[Contradiction]
    ambiguities: list[Ambiguity]
    deliverables: list[ValidatedDeliverable]
    warnings: list[ValidationWarning]
    sources: list[ProcessedSource] = field(default_factory=list)


# --------------------------------------------------------------------------- helpers

def _numbers_in(text: str) -> set[str]:
    out: set[str] = set()
    for m in _NUMBER_RE.finditer(text or ""):
        raw = m.group(1).replace(",", "").rstrip(".")
        try:
            val = float(raw) * _UNIT_MULT.get((m.group(2) or "").lower(), 1)
        except ValueError:
            continue
        # Normalise integers written as 10000.0
        out.add(str(int(val)) if val.is_integer() else str(val))
    return out


def _stem_prefix(word: str) -> str:
    return word[:5]


# Content words that carry no requirement on their own. A quote whose only content words are
# generic words like these ("for my business", "something for the company") cannot anchor a
# confirmed requirement.
_GENERIC_QUOTE_TOKENS = frozenset({
    "business", "company", "project", "solution", "something", "thing", "stuff",
    "service", "work", "idea", "product", "general", "overall", "client",
})


# Words that are routine paraphrases in requirement descriptions. Two tokens in the same group are
# treated as equivalent when checking whether an interpretation adds information the client did
# not state. This is deliberately conservative: only clear synonyms belong here.
_PARAPHRASE_GROUPS: list[set[str]] = [
    {"display", "show", "present", "render", "exhibit", "list"},
    {"provide", "offer", "give", "deliver", "supply", "include", "feature", "allow", "enable", "let", "permit"},
    {"source", "reference", "citation", "cite"},
    {"answer", "response", "reply"},
    {"chatbot", "assistant", "bot"},
    {"user", "visitor", "customer", "client", "member", "shopper", "patient", "student", "audience"},
    {"enquiry", "inquiry", "message", "contact"},
    {"detail", "information", "info"},
    {"secure", "protect", "safeguard"},
    {"accurate", "correct", "factual", "precise"},
    {"prevent", "avoid", "stop"},
    {"quickly", "fast", "rapid", "promptly", "soon"},
    {"affordable", "cheap", "economical"},
    {"photo", "image", "picture"},
    {"receive", "get", "accept"},
    {"manage", "handle", "administer", "control"},
    {"create", "build", "develop", "design"},
    {"view", "see", "browse", "read"},
    {"purchase", "buy", "order"},
    {"pay", "payment", "checkout", "billing"},
    {"login", "signin", "signup", "authentication", "account", "sign", "register", "registration", "verify", "verification"},
    {"booking", "reservation", "appointment"},
    {"dashboard", "panel", "portal", "console"},
    {"integration", "integrate", "connect", "sync"},
    {"analytics", "tracking"},
]
_TOKEN_GROUP: dict[str, int] = {tok: gi for gi, group in enumerate(_PARAPHRASE_GROUPS) for tok in group}

# Concrete feature / technology terms. If a description names one of these and the request (or quote)
# never mentions it (nor a synonym from the same group), the interpretation invented functionality.
_FEATURE_GROUPS: list[set[str]] = [
    {"crm"}, {"hubspot"}, {"salesforce"}, {"zoho"}, {"mailchimp"}, {"stripe"}, {"paypal"},
    {"razorpay"}, {"phonepe"}, {"paytm"}, {"twilio"}, {"sendgrid"}, {"openai"}, {"gpt"}, {"gemini"},
    {"loyalty"}, {"chatbot"}, {"dashboard", "panel", "portal", "console"}, {"api", "webhook"},
    {"sms"}, {"whatsapp"}, {"export", "download"}, {"import", "upload"}, {"inventory", "stock"},
    {"invoice", "invoices", "billing"}, {"seo"}, {"blog"}, {"login", "signin", "signup", "authentication", "sign", "register", "registration"},
    {"wishlist"}, {"coupon", "discount"}, {"subscription", "recurring"}, {"offline"},
    {"multilingual"}, {"booking", "reservation", "appointment"}, {"payment", "checkout"},
    {"search"}, {"filter", "filters"}, {"map", "maps"}, {"video"}, {"analytics", "tracking"},
]
_FEATURE_LABELS: dict[str, str] = {
    "crm": "CRM", "hubspot": "HubSpot", "salesforce": "Salesforce", "zoho": "Zoho", "mailchimp": "Mailchimp",
    "stripe": "Stripe", "paypal": "PayPal", "razorpay": "Razorpay", "phonepe": "PhonePe", "paytm": "Paytm",
    "twilio": "Twilio", "sendgrid": "SendGrid", "openai": "OpenAI", "gpt": "GPT", "gemini": "Gemini",
    "loyalty": "loyalty programme", "chatbot": "chatbot", "dashboard": "dashboard", "api": "API",
    "sms": "SMS", "whatsapp": "WhatsApp", "export": "export", "import": "import", "inventory": "inventory",
    "invoice": "invoicing", "seo": "SEO", "blog": "blog", "login": "login/accounts",
    "wishlist": "wishlist", "coupon": "coupons", "subscription": "subscriptions", "offline": "offline mode",
    "multilingual": "multiple languages", "booking": "booking", "payment": "payment", "search": "search",
    "filter": "filters", "map": "map", "video": "video", "analytics": "analytics",
}


def _group_of(token: str) -> int | None:
    if token in _TOKEN_GROUP:
        return _TOKEN_GROUP[token]
    if len(token) > 4 and token.endswith("s"):
        return _TOKEN_GROUP.get(token[:-1])
    return None


def _unknown_tokens(tokens: set[str], known: set[str]) -> set[str]:
    """Tokens in `tokens` that are not represented in `known`, allowing simple morphological
    variants (5-character stems) and paraphrase synonyms from _PARAPHRASE_GROUPS."""
    known_stems = {_stem_prefix(t) for t in known}
    known_groups = {g for t in known if (g := _group_of(t)) is not None}
    out: set[str] = set()
    for t in tokens:
        if t in known:
            continue
        if len(t) >= 5 and _stem_prefix(t) in known_stems:
            continue
        g = _group_of(t)
        if g is not None and g in known_groups:
            continue
        out.add(t)
    return out


def _tokenize_simple(text: str) -> set[str]:
    return set(content_tokens(text))


def _invented_features(description: str, known_text: str) -> list[str]:
    """Concrete functionality named in the description that never appears (nor is paraphrased or
    given as a synonym) in the quote or the original request."""
    desc_tokens = _tokenize_simple(description)
    known_tokens = _tokenize_simple(known_text)
    known_stems = {_stem_prefix(t) for t in known_tokens}
    known_paraphrase_groups = {g for t in known_tokens if (g := _group_of(t)) is not None}
    # When the known text already mentions a concrete payment provider in the same feature group
    # (e.g. Razorpay), a description that says "payments" or "checkout" is the same capability
    # expressed in generic words — not an invented feature.
    known_payment_vendor = bool(known_tokens & {"razorpay", "stripe", "paypal", "phonepe", "paytm"})
    invented: list[str] = []
    for group in _FEATURE_GROUPS:
        desc_hits = desc_tokens & group
        if not desc_hits:
            continue
        # Some groups mix a feature with generic members: e.g. {"payment", "checkout"}.
        # Check each matched term rather than the whole group, so that a paraphrase of one
        # member ("checkout" for a request that says "pay") is not reported as invented.
        represented_group = bool(known_tokens & group)
        if not represented_group:
            represented_group = any(len(t) >= 5 and _stem_prefix(t) in known_stems for t in group)
        if not represented_group:
            represented_group = any((g := _group_of(t)) is not None and g in known_paraphrase_groups for t in group)
        if represented_group:
            continue
        # A payment/checkout term is represented by a named payment vendor in the request.
        if desc_hits <= {"payment", "checkout"} and known_payment_vendor:
            continue
        # Also consider paraphrase groups: if the description says "checkout" and the request says
        # "pay", both sit in the same paraphrase group ("pay", "payment", "checkout", "billing").
        desc_groups = {g for t in desc_hits if (g := _group_of(t)) is not None}
        if desc_groups and desc_groups & known_paraphrase_groups:
            continue
        label = _FEATURE_LABELS.get(sorted(group)[0], sorted(group)[0])
        invented.append(label)
    return sorted(set(invented))


def _detect_currency(text: str) -> str:
    """Currency explicitly stated in the text (normalised code), or '' when none is stated."""
    t = text or ""
    if re.search(r"₹|(?i:(?<![\w])rs\.?(?![\w])|\binr\b|\brupees?\b)", t):
        return "INR"
    if re.search(r"\$|(?i:\busd\b|\bdollars?\b)", t):
        return "USD"
    if re.search(r"€|(?i:\beur\b|\beuros?\b)", t):
        return "EUR"
    if re.search(r"£|(?i:\bgbp\b|\bpounds?\b)", t):
        return "GBP"
    return ""


_FLEXIBLE_BUDGET_RE = re.compile(
    r"(?i)\b(?:flexible|negotiable|can\s+(?:stretch|go\s+up|increase)|willing\s+to\s+(?:pay|spend)\s+more|"
    r"open\s+to\s+(?:a\s+)?(?:higher|more|reasonable)|no\s+fixed\s+budget|not\s+(?:a\s+)?fixed\s+budget|"
    r"depends?\s+on\s+(?:the\s+)?scope|modest\s+increase)\b"
)


def _is_negated(text: str) -> bool:
    return bool(lexicons.NEGATION_RE.search(text or ""))


def _overlaps(a: EvidenceSpan, b: EvidenceSpan) -> bool:
    if a.source_id and b.source_id and a.source_id != b.source_id:
        return False
    return a.start < b.end and b.start < a.end


def _as_sources(value) -> list[ProcessedSource]:
    if isinstance(value, ProcessedInput):
        return [processed_input_to_source(value)]
    if isinstance(value, ProcessedSource):
        return [value]
    return list(value or [])


def _sources_by_id(sources: list[ProcessedSource]) -> dict[str, ProcessedSource]:
    return {s.source_id: s for s in sources}


def make_stable_key(source_id: str, title: str, quote: str) -> str:
    """Logical identity of a requirement across analyses.

    Derived from the evidence (source + normalised quote), not the model's title, so a reworded
    title for the same quote keeps the same key. `title` is only a fallback when there is no quote.
    """
    basis = normalize_ws(quote).lower() if quote and quote.strip() else normalize_ws(title).lower()
    raw = f"{source_id}|{basis}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _combined_text(sources: list[ProcessedSource]) -> str:
    return "\n".join(s.original_text for s in sources)


def _source_for_span(span: EvidenceSpan | None, sources: list[ProcessedSource]) -> ProcessedSource | None:
    if span is None:
        return None
    if span.source_id:
        for s in sources:
            if s.source_id == span.source_id:
                return s
    return sources[0] if sources else None


def _overlaps_any(span: EvidenceSpan, spans: list[EvidenceSpan]) -> bool:
    return any(_overlaps(span, s) for s in spans)


def _sentence_span_for(text: str, start: int, end: int) -> tuple[int, int, str]:
    """Return the trimmed sentence span that contains [start, end) in the ORIGINAL text."""
    for s, e, seg in split_sentences(text):
        if s <= start and end <= e:
            lead = len(seg) - len(seg.lstrip())
            trail = len(seg) - len(seg.rstrip())
            return s + lead, e - trail, text[s + lead:e - trail]
    return start, end, text[start:end]


_CONTRAST_WORD_RE = re.compile(r"(?i)\b(?:but|however|although|though|yet|whereas|while)\b")


def _expand_to_clause(text: str, start: int, end: int) -> tuple[int, int]:
    """Expand a match to its clause boundaries (comma/semicolon/period/newline or a
    contrast conjunction such as 'but'), so a quote never bleeds into the opposing clause."""
    left = start
    while left > 0 and text[left - 1] not in ",;.!?\n":
        left -= 1
    right = end
    while right < len(text) and text[right] not in ",;.!?\n":
        right += 1
    for m in _CONTRAST_WORD_RE.finditer(text, left, right):
        if m.end() <= start:
            # Contrast word before the match: the match's clause starts after it.
            left = m.end()
        elif m.start() >= end:
            # Contrast word after the match: the match's clause ends before it.
            right = m.start()
            break
    while left < right and text[left].isspace():
        left += 1
    while right > left and text[right - 1].isspace():
        right -= 1
    return left, right


def _warn(warnings: list[ValidationWarning], code: str, message: str, related_id: str = "",
          severity: str = "warning") -> None:
    warnings.append(ValidationWarning(code=code, message=message, severity=severity, related_id=related_id))  # type: ignore[arg-type]


# --------------------------------------------------------------------------- ambiguities

def detect_ambiguities(text: str, source: ProcessedSource | None = None) -> list[Ambiguity]:
    """Scan a text for vague expressions not resolved by nearby context.

    When `source` is given, spans are annotated with its provenance and the ambiguity records
    its source id/label.
    """
    found: list[Ambiguity] = []
    sentences = split_sentences(text)
    counter = 0
    seen: set[tuple[str, int]] = set()
    src_id = source.source_id if source else ""
    src_label = source.label if source else ""
    src_kind = source.kind if source else ""

    for s, e, seg in sentences:
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        sent_start, sent_end = s + lead, e - trail
        sentence = text[sent_start:sent_end]
        if not sentence:
            continue
        has_measure = bool(lexicons.MEASURE_RE.search(sentence))
        has_reference = bool(lexicons.REFERENCE_RE.search(sentence))
        cat_measure = {
            "cost": bool(lexicons.COST_MEASURE_RE.search(sentence)),
            "time": bool(lexicons.TIME_MEASURE_RE.search(sentence)),
            "performance": bool(lexicons.PERFORMANCE_MEASURE_RE.search(sentence)),
        }

        for term in lexicons.VAGUE_TERMS:
            for m in term.pattern.finditer(sentence):
                key = (term.key, sent_start + m.start())
                if key in seen:
                    continue
                # Context resolution: a concrete measure/reference relevant to the term's category.
                resolved = False
                if term.context_resolvable:
                    if term.category in ("design", "usability") and (has_reference or has_measure):
                        resolved = True
                    elif term.category in ("performance", "time", "cost") and cat_measure.get(term.category, False):
                        resolved = True
                # "inspired by / similar to <named site or brand>" is actionable when the reference is named.
                if term.key == "similar":
                    after = sentence[m.end():m.end() + 60]
                    if re.match(r"\s*(?:(?:a|an|the)\s+)?(?:[a-z0-9-]+\.[a-z]{2,}|[A-Z][\w&]+(?:\s+[A-Z][\w&]+)*)", after):
                        resolved = True
                # "around" only counts as vague in a budget context
                if term.key == "around":
                    after = sentence[m.end():m.end() + 24]
                    currency_after = re.match(r"\s*(?:₹|rs\.?|\$|inr|usd|€|£)\s*\d", after, re.IGNORECASE)
                    unit_after = re.match(r"\s*\d[\d,.]*\s*(?:k|thousand|lakhs?|lacs?|crores?|rupees|rs\.?|inr|usd|dollars)\b", after, re.IGNORECASE)
                    budget_word = re.search(r"(?i)\b(?:budget|price|cost|spend|pay|invest|charge|quote|fee)\b", sentence)
                    if not (currency_after or unit_after or budget_word):
                        continue
                seen.add(key)
                counter += 1
                evidence_span = EvidenceSpan(start=sent_start, end=sent_end, text=sentence)
                term_span = EvidenceSpan(start=sent_start + m.start(), end=sent_start + m.end(), text=m.group(0))
                if source is not None:
                    evidence_span = annotate_span(evidence_span, source)
                    term_span = annotate_span(term_span, source)
                found.append(
                    Ambiguity(
                        id=f"AMB-{counter}",
                        term=m.group(0).rstrip("."),
                        category=term.category,
                        quote=sentence,
                        evidence=evidence_span,
                        term_span=term_span,
                        why=term.why,
                        question=term.question,
                        resolved=resolved,
                        source="rules",
                        source_id=src_id,
                        source_label=src_label,
                        source_kind=src_kind,
                    )
                )
    return found


# --------------------------------------------------------------------------- contradictions

@dataclass
class _ConflictRule:
    key: str
    title: str
    positive: re.Pattern[str]
    block: re.Pattern[str]
    explanation: str
    severity: Priority = Priority.HIGH


_CONFLICT_RULES: list[_ConflictRule] = [
    _ConflictRule(
        key="payment_online_vs_blocked",
        title="Online payments requested but website payments ruled out",
        positive=lexicons.PAYMENT_POSITIVE_RE,
        block=lexicons.PAYMENT_BLOCK_RE,
        explanation="The request asks for online payments/checkout, but also says customers should not pay through the website.",
        severity=Priority.BLOCKER,
    ),
    _ConflictRule(
        key="accounts_vs_none",
        title="Customer accounts requested but accounts ruled out",
        positive=lexicons.ACCOUNT_POSITIVE_RE,
        block=lexicons.ACCOUNT_BLOCK_RE,
        explanation="The request asks for user/customer accounts or login, but also says accounts or registration are not wanted.",
    ),
    _ConflictRule(
        key="urgent_vs_flexible",
        title="Urgent deadline stated alongside 'no rush'",
        positive=lexicons.URGENT_RE,
        block=lexicons.FLEXIBLE_RE,
        explanation="The request says the work is urgent / has a fixed deadline, but also says there is no rush or the timeline is flexible.",
        severity=Priority.MEDIUM,
    ),
    _ConflictRule(
        key="website_vs_none",
        title="Website requested but 'no website' stated",
        positive=lexicons.WEBSITE_POSITIVE_RE,
        block=lexicons.NO_WEBSITE_RE,
        explanation="The request asks for a website but also says a website is not needed.",
    ),
    _ConflictRule(
        key="app_vs_none",
        title="Mobile app requested but app ruled out",
        positive=lexicons.APP_POSITIVE_RE,
        block=lexicons.NO_APP_RE,
        explanation="The request asks for a mobile app but also says an app is not needed.",
    ),
]


def _match_spans(pattern: re.Pattern[str], text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in pattern.finditer(text)]


_RULE_KEY_BY_TITLE: dict[str, str] = {rule.title: rule.key for rule in _CONFLICT_RULES}


def _normalized_evidence_span(text: str, span: EvidenceSpan | None) -> tuple[int, int] | None:
    """Normalise an evidence span to the trimmed sentence region that contains it.

    Several phrases of the same conflict inside one sentence (e.g. "online payments and card
    payments", or "urgently, it is a fixed deadline") normalise to the same region, so they are
    one conflict. Statements in different sentences stay distinct.
    """
    if span is None:
        return None
    first_start: int | None = None
    last_end: int | None = None
    for s, e, seg in split_sentences(text):
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        ts, te = s + lead, e - trail
        if te <= span.start or ts >= span.end:
            continue
        if first_start is None:
            first_start = ts
        last_end = te
    if first_start is None or last_end is None:
        return (span.start, span.end)
    return (first_start, last_end)


def _conflict_signature(
    text: str, conflict_type: str, a: EvidenceSpan | None, b: EvidenceSpan | None
) -> tuple[str, tuple[tuple[int, int], tuple[int, int]]] | None:
    """Identity of a conflict: normalised conflict type + unordered pair of normalised evidence spans.

    Order does not matter: a model may quote the two conflicting sides in either order.
    """
    ka = _normalized_evidence_span(text, a)
    kb = _normalized_evidence_span(text, b)
    if ka is None or kb is None:
        return None
    return (conflict_type, tuple(sorted((ka, kb))))


def _conflict_type_from_quotes(quote_a: str, quote_b: str) -> str:
    """Normalised conflict type for a model-proposed pair: the matching rule key when the
    statements fit a known conflict pattern, otherwise the generic type 'other'."""
    for rule in _CONFLICT_RULES:
        if (rule.positive.search(quote_a) and rule.block.search(quote_b)) or (
            rule.positive.search(quote_b) and rule.block.search(quote_a)
        ):
            return rule.key
    return "other"


def _conflict_type_for_spans(text: str, a: EvidenceSpan | None, b: EvidenceSpan | None) -> str:
    """Normalised conflict type for a pair of evidence spans.

    The model's quotes can be short fragments that do not themselves contain the full conflict
    wording, so when the fragments match no rule the sentences containing them are checked too.
    """
    if a is None or b is None:
        return "other"
    t = _conflict_type_from_quotes(text[a.start:a.end], text[b.start:b.end])
    if t != "other":
        return t
    ka = _normalized_evidence_span(text, a)
    kb = _normalized_evidence_span(text, b)
    if ka and kb:
        return _conflict_type_from_quotes(text[ka[0]:ka[1]], text[kb[0]:kb[1]])
    return "other"


def _conflict_type_of(c: Contradiction, text: str) -> str:
    if c.detected_by == "rules":
        return _RULE_KEY_BY_TITLE.get(c.title, _conflict_type_for_spans(text, c.evidence_a, c.evidence_b))
    return _conflict_type_for_spans(text, c.evidence_a, c.evidence_b)


def detect_rule_contradictions(text: str, source: ProcessedSource | None = None) -> list[Contradiction]:
    out: list[Contradiction] = []
    seen: set[tuple] = set()
    for rule in _CONFLICT_RULES:
        pos = _match_spans(rule.positive, text)
        blk = _match_spans(rule.block, text)
        if not pos or not blk:
            continue
        # Skip when the block pattern is simply the positive phrase inside a negation
        # (e.g. "no online payments" matches both) — only count genuinely separate statements.
        for ps, pe in pos:
            # Ensure positive match is not itself inside a negated clause (e.g. "no online payment")
            a_l, a_r = _expand_to_clause(text, ps, pe)
            if _is_negated(text[a_l:a_r]):
                continue
            for bs, be in blk:
                if _overlaps(EvidenceSpan(start=ps, end=pe, text=""), EvidenceSpan(start=bs, end=be, text="")):
                    continue
                b_l, b_r = _expand_to_clause(text, bs, be)
                a_span = EvidenceSpan(start=a_l, end=a_r, text=text[a_l:a_r])
                b_span = EvidenceSpan(start=b_l, end=b_r, text=text[b_l:b_r])
                if source is not None:
                    a_span = annotate_span(a_span, source)
                    b_span = annotate_span(b_span, source)
                # Several phrases of the same conflict kind in one clause (e.g. "online payments
                # and card payments") expand to the same clause. Identity = conflict type +
                # unordered evidence regions, so that is one conflict, not several.
                sig = _conflict_signature(text, rule.key, a_span, b_span)
                if sig is not None and sig in seen:
                    # Same conflict already recorded from another phrase of this rule — keep
                    # looking at other blocking statements, which may be a distinct conflict.
                    continue
                if sig is not None:
                    seen.add(sig)
                out.append(
                    Contradiction(
                        id=f"CON-{len(out) + 1}",
                        title=rule.title,
                        description=rule.explanation,
                        quote_a=text[a_l:a_r],
                        quote_b=text[b_l:b_r],
                        evidence_a=a_span,
                        evidence_b=b_span,
                        severity=rule.severity,
                        detected_by="rules",
                        source_a_id=source.source_id if source else "",
                        source_a_label=source.label if source else "",
                        source_b_id=source.source_id if source else "",
                        source_b_label=source.label if source else "",
                    )
                )
                break
    return out


def detect_cross_source_rule_contradictions(sources: list[ProcessedSource]) -> list[Contradiction]:
    """Detect rule-based conflicts where the positive and blocking statements come from
    different sources (e.g. a PDF says payments are required, a client answer says no payments)."""
    out: list[Contradiction] = []
    if len(sources) < 2:
        return out
    for rule in _CONFLICT_RULES:
        for src_a in sources:
            pos = _match_spans(rule.positive, src_a.original_text)
            if not pos:
                continue
            for ps, pe in pos:
                a_l, a_r = _expand_to_clause(src_a.original_text, ps, pe)
                if _is_negated(src_a.original_text[a_l:a_r]):
                    continue
                for src_b in sources:
                    if src_b.source_id == src_a.source_id:
                        continue
                    blk = _match_spans(rule.block, src_b.original_text)
                    if not blk:
                        continue
                    bs, be = blk[0]
                    b_l, b_r = _expand_to_clause(src_b.original_text, bs, be)
                    a_span = annotate_span(EvidenceSpan(start=a_l, end=a_r, text=src_a.original_text[a_l:a_r]), src_a)
                    b_span = annotate_span(EvidenceSpan(start=b_l, end=b_r, text=src_b.original_text[b_l:b_r]), src_b)
                    out.append(
                        Contradiction(
                            id="",
                            title=f"{rule.title} (across sources)",
                            description=(
                                f"{rule.explanation} The first statement is in “{src_a.label}” and the "
                                f"conflicting statement is in “{src_b.label}”."
                            ),
                            quote_a=a_span.text,
                            quote_b=b_span.text,
                            evidence_a=a_span,
                            evidence_b=b_span,
                            severity=rule.severity,
                            detected_by="rules",
                            source_a_id=src_a.source_id,
                            source_a_label=src_a.label,
                            source_b_id=src_b.source_id,
                            source_b_label=src_b.label,
                        )
                    )
    return out


def detect_rule_contradictions_multi(sources: list[ProcessedSource]) -> list[Contradiction]:
    """Rule contradictions within each source plus cross-source rule conflicts."""
    out: list[Contradiction] = []
    for src in sources:
        out.extend(detect_rule_contradictions(src.original_text, source=src))
    out.extend(detect_cross_source_rule_contradictions(sources))
    for i, c in enumerate(out, 1):
        c.id = f"CON-{i}"
    return out


def _span_source_text(span: EvidenceSpan | None, sources: list[ProcessedSource], fallback: str) -> str:
    src = _source_for_span(span, sources)
    return src.original_text if src is not None else fallback


def _conflict_type_for_spans_multi(sources: list[ProcessedSource], a: EvidenceSpan | None, b: EvidenceSpan | None) -> str:
    if a is None or b is None:
        return "other"
    ta = _span_source_text(a, sources, "")
    tb = _span_source_text(b, sources, "")
    if not ta or not tb:
        return "other"
    t = _conflict_type_from_quotes(ta[a.start:a.end], tb[b.start:b.end])
    if t != "other":
        return t
    ka = _normalized_evidence_span(ta, a)
    kb = _normalized_evidence_span(tb, b)
    if ka and kb:
        return _conflict_type_from_quotes(ta[ka[0]:ka[1]], tb[kb[0]:kb[1]])
    return "other"


def _conflict_signature_multi(
    sources: list[ProcessedSource], conflict_type: str, a: EvidenceSpan | None, b: EvidenceSpan | None
) -> tuple | None:
    if a is None or b is None:
        return None
    ta = _span_source_text(a, sources, "")
    tb = _span_source_text(b, sources, "")
    ka = _normalized_evidence_span(ta, a) if ta else None
    kb = _normalized_evidence_span(tb, b) if tb else None
    if ka is None or kb is None:
        return None
    left = (a.source_id, ka)
    right = (b.source_id, kb)
    return (conflict_type, tuple(sorted((left, right))))


def _conflict_type_of_multi(c: Contradiction, sources: list[ProcessedSource]) -> str:
    if c.detected_by == "rules":
        return _RULE_KEY_BY_TITLE.get(c.title.replace(" (across sources)", ""), _conflict_type_for_spans_multi(sources, c.evidence_a, c.evidence_b))
    return _conflict_type_for_spans_multi(sources, c.evidence_a, c.evidence_b)


def _merge_model_contradictions(
    model_items: list,
    sources: list[ProcessedSource],
    existing: list[Contradiction],
    warnings: list[ValidationWarning],
) -> list[Contradiction]:
    out = list(existing)
    seen: set[tuple] = set()
    for c in out:
        sig = _conflict_signature_multi(sources, _conflict_type_of_multi(c, sources), c.evidence_a, c.evidence_b)
        if sig is not None:
            seen.add(sig)
    for item in model_items:
        sa, spa, src_a = locate_quote_in_sources(item.quote_a, sources, getattr(item, "source_a", "") or "")
        sb, spb, src_b = locate_quote_in_sources(item.quote_b, sources, getattr(item, "source_b", "") or "")
        if sa not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) or sb not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED):
            _warn(warnings, "contradiction_evidence_unverified",
                  "A contradiction proposed by the AI could not be matched to exact text in the request and was dropped.", "CON-AI")
            continue
        ea, eb = spa[0], spb[0]
        # Duplicate = same normalised conflict type + the same statements (in either order),
        # whether the original came from the rule engine or an earlier model proposal.
        # A different conflict type over the same statements is a genuinely distinct conflict.
        conflict_type = _conflict_type_for_spans_multi(sources, ea, eb)
        sig = _conflict_signature_multi(sources, conflict_type, ea, eb)
        if sig is not None and sig in seen:
            continue
        if sig is not None:
            seen.add(sig)
        ta = _span_source_text(ea, sources, ea.text)
        tb = _span_source_text(eb, sources, eb.text)
        out.append(
            Contradiction(
                id=f"CON-{len(out) + 1}",
                title="Conflicting statements in the request",
                description=item.explanation or "The two quoted statements appear to conflict.",
                quote_a=ta[ea.start:ea.end],
                quote_b=tb[eb.start:eb.end],
                evidence_a=ea,
                evidence_b=eb,
                severity=Priority.HIGH,
                detected_by="ai",
                source_a_id=ea.source_id,
                source_a_label=ea.source_label,
                source_b_id=eb.source_id,
                source_b_label=eb.source_label,
            )
        )
    return out


# --------------------------------------------------------------------------- requirements

def _validate_requirement(
    raw: RawRequirement,
    index: int,
    processed: ProcessedInput | list[ProcessedSource] | ProcessedSource,
    ambiguities: list[Ambiguity],
    contradictions: list[Contradiction],
    warnings: list[ValidationWarning],
    *,
    resolving_source_ids: set[str] | None = None,
) -> Requirement:
    sources = _as_sources(processed)
    all_text = _combined_text(sources)
    reasons: list[str] = []
    flags: list[str] = []

    # --- 1. Evidence verification -----------------------------------------
    status, spans, source = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
    original = source.original_text if source is not None else (sources[0].original_text if sources else "")
    quote_text = original[spans[0].start:spans[0].end] if spans else ""

    if status == QuoteStatus.VERIFIED:
        reasons.append("Exact source quote found in the request.")
    elif status == QuoteStatus.NORMALIZED:
        reasons.append("Source quote found after ignoring whitespace/case differences.")
    elif status == QuoteStatus.PARTIAL:
        flags.append("quote_partial")
        reasons.append("Only part of the proposed quote exists in the request — the quote was altered or stitched together.")
        _warn(warnings, "quote_partial", f"Requirement {raw.id}: proposed quote only partially matches the request.", raw.id)
    elif status == QuoteStatus.FABRICATED:
        flags.append("quote_fabricated")
        reasons.append("The proposed source quote does not exist in the request (possible fabrication).")
        _warn(warnings, "quote_fabricated", f"Requirement {raw.id}: source quote was not found in the request and was rejected.", raw.id, "error")
    else:  # ABSENT
        flags.append("no_evidence")
        reasons.append("No source quote was provided — this claim is inferred, not stated by the client.")

    is_inferred = status in (QuoteStatus.ABSENT, QuoteStatus.FABRICATED)
    has_verified_evidence = status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED)

    text_for_checks = f"{raw.title}. {raw.description}"
    quote_tokens = set(content_tokens(quote_text))
    input_tokens = set(content_tokens(all_text))

    # --- 2. Interpretation validation -------------------------------------
    if has_verified_evidence:
        # 2a. Numbers in the description must be supported by the quote.
        desc_nums = _numbers_in(text_for_checks)
        quote_nums = _numbers_in(quote_text)
        unsupported_nums = desc_nums - quote_nums
        # Ignore trivially small numbers used as list markers (1, 2, 3) unless clearly a quantity
        unsupported_nums = {n for n in unsupported_nums if not (n.isdigit() and int(n) <= 3 and n not in quote_nums)}
        if unsupported_nums:
            # If the number exists elsewhere in the input, it is still not supported by THIS quote.
            flags.append("numeric_not_in_evidence")
            reasons.append(f"Numbers {', '.join(sorted(unsupported_nums))} in the interpretation do not appear in the quoted evidence.")
            _warn(warnings, "numeric_not_in_evidence",
                  f"Requirement {raw.id}: numeric values are not present in its source quote.", raw.id)

        # 2b. Negation handling.
        # If the quote is the very same text that forms a detected contradiction (e.g. "I want online
        # payments, but customers should not pay through the website"), the accurate diagnosis is the
        # contradiction itself — do not also claim the interpretation "dropped a negation".
        quote_in_contradiction = bool(spans) and any(
            ev is not None and _overlaps(spans[0], ev)
            for con in contradictions
            for ev in (con.evidence_a, con.evidence_b)
        )
        quote_neg = _is_negated(quote_text)
        desc_neg = _is_negated(text_for_checks)
        if quote_neg and not desc_neg and not quote_in_contradiction:
            flags.append("possible_negation_dropped")
            reasons.append("The quoted text contains a negation/exclusion, but the interpretation does not reflect it.")
            _warn(warnings, "negation_dropped", f"Requirement {raw.id}: the source quote is negated; interpretation may have dropped the negation.", raw.id)
        from_resolving_answer = bool(resolving_source_ids and source is not None and source.source_id in resolving_source_ids)
        if desc_neg and not quote_neg and not from_resolving_answer:
            flags.append("negation_without_evidence")
            reasons.append("The interpretation is phrased as an exclusion/negation that is not present in the quote.")
            _warn(warnings, "negation_added", f"Requirement {raw.id}: negation in the interpretation is not supported by the quote.", raw.id)
        elif desc_neg and not quote_neg and from_resolving_answer:
            reasons.append("Phrasing from the client's clarification answer, which resolved the earlier contradiction.")
        if quote_neg and raw.category in ("functional", "commerce", "authentication", "integration", "content", "admin"):
            # e.g. "no online payments" proposed as a functional requirement -> likely an exclusion, not scope.
            flags.append("negated_statement_as_requirement")
            reasons.append("The quote states something is NOT wanted, so it cannot be confirmed as in-scope functionality.")
            _warn(warnings, "negated_requirement", f"Requirement {raw.id} quotes a negated statement; it was moved to needs clarification instead of confirmed scope.", raw.id)

        # 2c. Unsupported additions. Distinguish two cases:
        #   (a) invented functionality — the description names a concrete feature, tool or capability
        #       (CRM, dashboard, SMS, loyalty programme, ...) that neither the quote nor the request
        #       mentions (not even by a synonym); always flagged;
        #   (b) paraphrase drift — most content words are absent but no concrete feature was invented
        #       (e.g. "display" vs "show", "reference" vs "source"); only flagged when very little of
        #       the description is supported by the request at all.
        # The AI-written title is a summary label and is not checked.
        desc_only_tokens = set(content_tokens(raw.description))
        if has_verified_evidence and quote_tokens and quote_tokens <= _GENERIC_QUOTE_TOKENS:
            # (0) Generic-anchor check: a quote made only of filler business words ("for my
            # business", "something for my company") does not state a requirement, however
            # confident the proposed classification is.
            flags.append("unsupported_addition")
            reasons.append("The quoted evidence contains only generic wording and does not state a concrete requirement.")
            _warn(warnings, "unsupported_addition",
                  f"Requirement {raw.id}: the source quote is too generic to support a confirmed requirement.", raw.id)
        if len(desc_only_tokens) >= 4:
            known_text = f"{quote_text} {all_text}"
            invented = _invented_features(raw.description, known_text)
            missing_in_quote = _unknown_tokens(desc_only_tokens, quote_tokens)
            missing_everywhere = _unknown_tokens(missing_in_quote, input_tokens)
            ratio = len(missing_in_quote) / len(desc_only_tokens)
            substantive = {t for t in missing_everywhere if len(t) >= 5}
            # Case (a): invented feature/tool names
            if invented:
                flags.append("unsupported_addition")
                reasons.append(
                    "The interpretation names functionality not mentioned in the quote or the request: "
                    + ", ".join(invented) + "."
                )
                _warn(warnings, "unsupported_addition",
                      f"Requirement {raw.id}: interpretation adds unsupported functionality ({', '.join(invented)}).", raw.id)
            # Case (b): almost the whole description is absent from the request (not a paraphrase)
            elif len(substantive) >= 5 and ratio > 0.85:
                flags.append("unsupported_addition")
                reasons.append(
                    "Most of the interpretation's wording does not appear in the quote or the request: "
                    + ", ".join(sorted(substantive)) + "."
                )
                _warn(warnings, "unsupported_addition",
                      f"Requirement {raw.id}: interpretation adds detail not supported by the request.", raw.id)
    else:
        # Inferred requirement: nothing to interpret against, but check if it contradicts a negation in the input.
        pass

    # --- 3. Ambiguity linkage ----------------------------------------------
    ambiguity_terms: list[str] = []
    if spans:
        for amb in ambiguities:
            if amb.resolved:
                continue
            same_source = not (amb.source_id and spans[0].source_id and amb.source_id != spans[0].source_id)
            if _overlaps(amb.term_span, spans[0]) or (has_verified_evidence and same_source and amb.term_span.text.lower() in quote_text.lower()):
                ambiguity_terms.append(amb.term)
                if raw.id not in amb.requirement_ids:
                    amb.requirement_ids.append(raw.id)
        if ambiguity_terms:
            reasons.append(f"Contains vague wording that needs a concrete decision: {', '.join(dict.fromkeys(ambiguity_terms))}.")
            flags.append("vague_wording")

    # --- 4. Contradiction linkage ------------------------------------------
    # A requirement is linked to a contradiction only when it overlaps a conflicting statement AND
    # talks about the same topic as the contradiction (so "online store" is not flagged just
    # because the accounts clause sits in the same sentence).
    contradiction_linked = False
    for con in contradictions:
        evs = [e for e in (con.evidence_a, con.evidence_b) if e is not None]
        if not (spans and any(_overlaps(s, ev) for s in spans for ev in evs)):
            continue
        stop = {"request", "asked", "asks", "statement", "statements", "elsewhere", "conflict", "conflicts", "says", "wanted"}
        title_tokens = set(content_tokens(con.title)) - stop
        topic_tokens = (title_tokens | set(content_tokens(con.description))) - stop
        req_tokens = set(content_tokens(f"{raw.title} {raw.description}"))
        title_overlap = title_tokens & req_tokens
        topic_overlap = topic_tokens & req_tokens
        if not title_overlap and len(topic_overlap) < 2 and not _is_negated(text_for_checks):
            continue
        contradiction_linked = True
        if raw.id not in con.related_requirement_ids:
            con.related_requirement_ids.append(raw.id)
    if contradiction_linked:
        reasons.append("Linked to a contradiction elsewhere in the request.")
        flags.append("contradiction")

    # --- 5. Final classification -------------------------------------------
    proposed = raw.proposed_classification
    blocking_flags = {
        "quote_partial", "quote_fabricated", "no_evidence", "numeric_not_in_evidence",
        "possible_negation_dropped", "negation_without_evidence", "negated_statement_as_requirement",
        "unsupported_addition", "vague_wording", "contradiction",
    }
    if proposed == "confirmed":
        if not has_verified_evidence:
            final = FinalClassification.UNCLEAR
            reasons.append("The AI proposed 'confirmed', but without verified evidence it cannot enter confirmed scope.")
            _warn(warnings, "confirmed_without_evidence",
                  f"Requirement {raw.id}: AI proposed 'confirmed' without verified evidence — downgraded to needs clarification.", raw.id)
        elif blocking_flags & set(flags):
            final = FinalClassification.UNCLEAR
            reasons.append("The AI proposed 'confirmed', but deterministic checks found issues — downgraded to needs clarification.")
        else:
            final = FinalClassification.CONFIRMED
    else:
        # proposed unclear or assumption
        final = FinalClassification.UNCLEAR
        if proposed == "assumption":
            reasons.append("The AI marked this as an assumption (inferred, not stated).")
        elif not reasons:
            reasons.append("The AI proposed this as unclear.")
        if not has_verified_evidence:
            is_inferred = True

    # Only verified evidence enters confirmed scope
    if final == FinalClassification.CONFIRMED and not has_verified_evidence:
        final = FinalClassification.UNCLEAR

    evidence = spans if has_verified_evidence else (spans if status == QuoteStatus.PARTIAL else [])
    if status == QuoteStatus.PARTIAL and spans:
        # Highlight only the verified fragment, never the invented remainder.
        evidence = spans

    src_id = source.source_id if source is not None else ""
    src_label = source.label if source is not None else ""
    return Requirement(
        id=raw.id or f"R{index}",
        title=raw.title.strip()[:120] or "Untitled requirement",
        description=raw.description.strip(),
        category=raw.category,
        proposed_classification=proposed,
        final_classification=final,
        source_quote=quote_text if has_verified_evidence else (raw.source_quote.strip() if status == QuoteStatus.PARTIAL else ""),
        quote_status=status,
        evidence=evidence,
        constraints=[c.strip() for c in raw.constraints if c and c.strip()][:6],
        rationale=raw.rationale.strip(),
        classification_reasons=reasons,
        is_inferred=is_inferred,
        ambiguity_terms=list(dict.fromkeys(ambiguity_terms)),
        review_flags=list(dict.fromkeys(flags)),
        source_id=src_id,
        source_label=src_label,
        stable_key=make_stable_key(src_id, raw.title, quote_text or raw.source_quote or ""),
    )


def _dedupe_and_reindex(reqs: list[Requirement]) -> list[Requirement]:
    out: list[Requirement] = []
    seen_ids: set[str] = set()
    for r in reqs:
        # Drop exact duplicates (same normalized title + overlapping evidence)
        dup = False
        for existing in out:
            if existing.title.lower().strip() == r.title.lower().strip():
                if existing.evidence and r.evidence and _overlaps_any(r.evidence[0], existing.evidence):
                    dup = True
                    break
                if not existing.evidence and not r.evidence and existing.description.lower().strip() == r.description.lower().strip():
                    dup = True
                    break
        if dup:
            continue
        rid = r.id.strip() if r.id and re.fullmatch(r"[A-Za-z0-9_\-]{1,12}", r.id.strip()) else ""
        if not rid or rid in seen_ids:
            rid = f"R{len(out) + 1}"
            while rid in seen_ids:
                rid = f"R{len(out) + 2}"
        r.id = rid
        seen_ids.add(rid)
        out.append(r)
    return out


# --------------------------------------------------------------------------- budget / timeline

_AMOUNT_RE = re.compile(
    r"(?i)(?:₹|rs\.?|inr|\$|usd|€|£)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?|lacs?|crores?|cr|thousand|million|m)?\b"
    r"|(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?|lacs?|crores?|cr|thousand|million|rupees?|inr|rs\.?|dollars?|usd)\b"
)
_BARE_NUMBER_RE = re.compile(r"(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\b(?!\s*(?:st|nd|rd|th|%|percent|pages?|products?|items?|days?|weeks?|months?|years?|users?|people|members?|classes?|rooms?|stars?)\b)")
_BUDGET_CONTEXT_RE = re.compile(r"(?i)\b(?:budget|price|cost|spend|invest|charge|quote|fee|salary|afford|range)\b")
_PHONE_LIKE_RE = re.compile(r"\+?\d[\d\s.\-()]{8,}\d")


def _parse_amounts(text: str) -> list[float]:
    """Extract money amounts ONLY from budget-like contexts.

    Bare numbers (page counts, phone numbers, dates, years) are ignored unless they
    carry a currency symbol, a magnitude suffix (k / lakh / crore / million), or sit
    in a sentence that talks about budget/price/cost.
    """
    vals: list[float] = []
    cleaned = _PHONE_LIKE_RE.sub(" ", text)  # phone-like digit runs are never amounts
    for sentence in re.split(r"(?<=[.!?\n;])\s+", cleaned):
        budget_ctx = bool(_BUDGET_CONTEXT_RE.search(sentence))
        matched_spans: list[tuple[int, int]] = []
        for m in _AMOUNT_RE.finditer(sentence):
            matched_spans.append((m.start(), m.end()))
            has_currency = m.group(1) is not None
            num = m.group(1) if has_currency else m.group(3)
            unit = (m.group(2) if has_currency else m.group(4)) or ""
            try:
                v = float(num.replace(",", ""))
            except (TypeError, ValueError):
                continue
            mult = {"k": 1_000, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
                    "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000, "m": 1_000_000, "million": 1_000_000}.get(unit.lower(), 1)
            vals.append(v * mult)
        if budget_ctx:
            # Bare numbers inside a budget sentence, e.g. "My budget is 40,000 but my partner says 80,000"
            for m in _BARE_NUMBER_RE.finditer(sentence):
                if any(a <= m.start() < b for a, b in matched_spans):
                    continue
                try:
                    v = float(m.group(1).replace(",", ""))
                except ValueError:
                    continue
                if v < 100 or 1900 <= v <= 2100:  # skip small counts and calendar years
                    continue
                vals.append(v)
    return vals


def _pick_source_for_cue(sources: list[ProcessedSource], cue_re, preferred: ProcessedSource | None) -> ProcessedSource | None:
    if preferred is not None:
        return preferred
    for s in sources:
        if cue_re.search(s.original_text):
            return s
    return sources[0] if sources else None


def _validate_budget(raw, processed: ProcessedInput | list[ProcessedSource] | ProcessedSource, warnings: list[ValidationWarning]) -> BudgetInfo:
    sources = _as_sources(processed)
    status, spans, source = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
    verified = status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED)
    review_notes: list[str] = []

    cue_source = _pick_source_for_cue(sources, lexicons.BUDGET_CUE_RE, source if verified else None)
    original = cue_source.original_text if cue_source is not None else ""
    cue_match = lexicons.BUDGET_CUE_RE.search(original)
    mentioned = bool(raw.mentioned or verified or cue_match)
    if raw.mentioned and not verified and not cue_match:
        mentioned = False
        review_notes.append("The AI reported a budget, but no budget figure or cue exists in the request.")
        _warn(warnings, "budget_unsupported", "A budget proposed by the AI was not supported by the request and was ignored.")
    elif mentioned and not verified:
        review_notes.append("A budget is mentioned in the request, but no exact supporting quote was verified.")
        if cue_match and not spans and cue_source is not None:
            s, e = _expand_to_clause(original, cue_match.start(), cue_match.end())
            spans = [annotate_span(EvidenceSpan(start=s, end=e, text=original[s:e]), cue_source)]
            status = QuoteStatus.VERIFIED
            source = cue_source

    quote_text = original[spans[0].start:spans[0].end] if spans and status != QuoteStatus.FABRICATED else ""
    amount_min, amount_max = raw.amount_min, raw.amount_max
    currency = ""
    currency_verified = False
    is_flexible = False
    is_flexible_verified = False
    if mentioned:
        # Does the request actually state a budget FIGURE (amount) anywhere?
        amounts = _parse_amounts(original)
        distinct = sorted({a for a in amounts if a >= 100})
        if not amounts:
            # Budget is discussed but no amount is given (e.g. "Please advise on the cost", "budget is flexible").
            mentioned = False
            amount_min = amount_max = None
            review_notes.append("The request talks about budget/cost but does not state a figure — treated as a missing budget.")
        else:
            request_numbers = _numbers_in(original) | {str(int(a)) if float(a).is_integer() else str(a) for a in amounts}
            for label, val in (("minimum", amount_min), ("maximum", amount_max)):
                if val is not None:
                    norm = str(int(val)) if float(val).is_integer() else str(val)
                    if norm not in request_numbers:
                        review_notes.append(f"The proposed {label} budget figure ({norm}) does not appear in the request; it was not used.")
                        if label == "minimum":
                            amount_min = None
                        else:
                            amount_max = None
            if amount_min is not None and amount_max is not None and amount_min > amount_max:
                amount_min, amount_max = amount_max, amount_min
                review_notes.append("Budget range was reversed by the AI and has been corrected.")

            # Currency: only what the request actually states (never inferred from the AI's proposal).
            detected_currency = _detect_currency(original)
            if detected_currency:
                currency = detected_currency
                currency_verified = True
                proposed_currency = raw.currency.strip().upper()
                # Accept a model currency that names the same currency differently (Rs / INR / rupees)
                aliases = {"RS": "INR", "RS.": "INR", "RUPEE": "INR", "RUPEES": "INR", "$": "USD", "US$": "USD", "€": "EUR", "£": "GBP"}
                norm_proposed = aliases.get(proposed_currency, proposed_currency)
                if proposed_currency and norm_proposed != detected_currency:
                    review_notes.append(
                        f"The AI proposed currency '{raw.currency.strip()}' but the request states {detected_currency}; the currency stated in the request was used."
                    )
            elif raw.currency.strip():
                review_notes.append("The AI proposed a currency, but the request does not state one; no currency was assumed.")
            else:
                review_notes.append("No currency is stated in the request; the amount is shown as written.")

            # Flexibility: only when the request explicitly says so. An approximate figure
            # ("around 50k") is NOT flexibility — it is surfaced as an unclear budget instead.
            flex_match = _FLEXIBLE_BUDGET_RE.search(original)
            if flex_match:
                is_flexible = True
                is_flexible_verified = True
            elif raw.is_flexible:
                review_notes.append("The AI marked the budget as flexible, but the request does not say so; treated as a firm figure.")

            if len(distinct) > 1:
                review_notes.append("Multiple budget figures appear in the request — the confirmed budget is unclear.")
                _warn(warnings, "multiple_budgets", "Multiple budget figures were mentioned; the final budget needs client confirmation.")
    else:
        amount_min = amount_max = None

    return BudgetInfo(
        mentioned=mentioned,
        amount_text=raw.amount_text.strip() if mentioned else "",
        amount_min=amount_min,
        amount_max=amount_max,
        currency=currency,
        currency_verified=currency_verified,
        is_flexible=is_flexible,
        is_flexible_verified=is_flexible_verified,
        notes=raw.notes.strip() if mentioned else "",
        source_quote=quote_text,
        quote_status=status if mentioned else QuoteStatus.ABSENT,
        evidence=spans if verified or (mentioned and spans) else [],
        review_notes=review_notes,
    )


def _validate_timeline(raw, processed: ProcessedInput | list[ProcessedSource] | ProcessedSource, warnings: list[ValidationWarning]) -> TimelineInfo:
    sources = _as_sources(processed)
    status, spans, source = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
    verified = status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED)
    review_notes: list[str] = []

    cue_source = _pick_source_for_cue(sources, lexicons.TIMELINE_CUE_RE, source if verified else None)
    original = cue_source.original_text if cue_source is not None else ""
    cue_match = lexicons.TIMELINE_CUE_RE.search(original)

    mentioned = bool(raw.mentioned or verified or cue_match)
    if raw.mentioned and not verified and not cue_match:
        mentioned = False
        review_notes.append("The AI reported a timeline, but no deadline or duration appears in the request.")
        _warn(warnings, "timeline_unsupported", "A timeline proposed by the AI was not supported by the request and was ignored.")
    elif mentioned and not verified:
        if cue_match and cue_source is not None:
            s, e = _expand_to_clause(original, cue_match.start(), cue_match.end())
            spans = [annotate_span(EvidenceSpan(start=s, end=e, text=original[s:e]), cue_source)]
            status = QuoteStatus.VERIFIED
            source = cue_source
            review_notes.append("Timeline was detected in the request; the supporting phrase is highlighted.")
        else:
            review_notes.append("A timeline is mentioned, but no exact supporting quote was verified.")

    quote_text = original[spans[0].start:spans[0].end] if spans and status != QuoteStatus.FABRICATED else ""
    deadline_iso = raw.deadline_iso.strip()
    if deadline_iso:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline_iso):
            deadline_iso = ""
            review_notes.append("The proposed ISO deadline was not a valid date and was discarded.")
        else:
            year, month, day = deadline_iso.split("-")
            mi = int(month) - 1
            month_name = _MONTHS[mi] if 0 <= mi < 12 else ""
            haystack = (quote_text or original).lower()
            day_ok = bool(re.search(rf"(?<!\d)0?{int(day)}(?:st|nd|rd|th)?(?!\d)", haystack))
            month_ok = month_name in haystack or f"{int(day)}/{int(month)}" in haystack or f"{int(day)}-{int(month)}" in haystack
            if not (day_ok and month_ok):
                deadline_iso = ""
                review_notes.append("The proposed calendar date is not supported by the request text and was discarded.")
    if mentioned:
        event_deadline = re.search(
            r"(?i)\bbefore\s+(?:diwali|christmas|new\s+year|eid|holi|raksha|navratri|durga\s+puja|ganesh|onam|pongal|baisakhi|"
            r"independence\s+day|republic\s+day|valentine|black\s+friday|summer|winter|monsoon|the\s+festive\s+season|the\s+festival|"
            r"the\s+wedding\s+season|the\s+holidays?)\b",
            quote_text or original,
        )
        if not deadline_iso and not raw.duration_text.strip():
            # Try to infer duration text from the verified quote
            m = re.search(r"(?i)\b(?:within|in)\s+\d+\s+(?:days?|weeks?|months?)\b", quote_text or original)
            if m and not raw.duration_text:
                review_notes.append("Timeline is relative (duration-based); the exact delivery date depends on the project start date.")
        if event_deadline and not deadline_iso:
            event_name = event_deadline.group(0)[len("before "):].strip()
            review_notes.append(f"The deadline is anchored to an event ('{event_name}') rather than a calendar date — confirm the exact date with the client.")
            _warn(warnings, "event_anchored_deadline", f"The deadline refers to '{event_name}' rather than a calendar date; confirm the exact date.")
        if raw.is_fixed and not deadline_iso and not event_deadline and not re.search(r"(?i)\b(?:fixed|hard|strict|must)\b", quote_text or ""):
            review_notes.append("The AI marked the deadline as fixed, but the request does not say so; treated as flexible.")
        explicit_fixed = bool(re.search(r"(?i)\b(?:fixed|hard|strict|non[\s-]?negotiable|must\s+(?:be\s+)?(?:launched|delivered|live|ready)|deadline\s+is|launch\s+date\s+is\s+fixed)\b", quote_text or ""))
        is_fixed = bool(raw.is_fixed) and (bool(deadline_iso) or bool(event_deadline) or explicit_fixed)
        is_fixed_verified = is_fixed and (explicit_fixed or bool(event_deadline))
        is_event_anchored = bool(event_deadline) and not deadline_iso
    else:
        deadline_iso = ""
        is_fixed = False
        is_fixed_verified = False
        is_event_anchored = False

    return TimelineInfo(
        mentioned=mentioned,
        deadline_text=raw.deadline_text.strip() if mentioned else "",
        deadline_iso=deadline_iso,
        duration_text=raw.duration_text.strip() if mentioned else "",
        is_fixed=is_fixed,
        is_fixed_verified=is_fixed_verified,
        is_event_anchored=is_event_anchored,
        notes=raw.notes.strip() if mentioned else "",
        source_quote=quote_text,
        quote_status=status if mentioned else QuoteStatus.ABSENT,
        evidence=spans if mentioned and spans else [],
        review_notes=review_notes,
    )


_AMBIGUITY_CATEGORY_TO_REQ_CATEGORY = {
    "design": "design",
    "usability": "non_functional",
    "performance": "non_functional",
    "time": "non_functional",
    "cost": "commerce",
    "scope": "other",
}


def _synthesize_ambiguity_requirements(ambiguities: list[Ambiguity]) -> list[tuple[Requirement, list[Ambiguity]]]:
    """Create explicit 'Needs clarification' entries for unresolved ambiguities that no AI-proposed
    requirement covers (vague design preferences, usability expectations, approximate budgets,
    unspecified deadlines, open-ended scope wording). Related terms in the same category are merged
    into one entry (e.g. 'modern' and 'premium' -> 'Undefined design direction').

    Returns (requirement, ambiguities) pairs; the caller assigns ids and links the ambiguities.
    """
    groups: dict[str, list[Ambiguity]] = {}
    order: list[str] = []
    for amb in ambiguities:
        if amb.resolved or amb.requirement_ids:
            continue  # already linked to a requirement, which is downgraded / shown as unclear
        cat = amb.category if amb.category in _AMBIGUITY_CATEGORY_TO_REQ_CATEGORY else "scope"
        # Design/usability/performance/time/cost terms are merged by category within one source
        # (e.g. "modern" and "premium" in different sentences are the same design decision).
        # Open-ended scope wording is merged only within the same sentence; sources never mix.
        group_key = f"{cat}:{amb.source_id}" if cat != "scope" else f"scope:{amb.source_id}:{amb.evidence.start}:{amb.evidence.end}"
        if group_key not in groups:
            groups[group_key] = []
            order.append(group_key)
        groups[group_key].append(amb)

    out: list[tuple[Requirement, list[Ambiguity]]] = []
    for group_key in order:
        items = groups[group_key]
        cat = group_key.split(":")[0]
        terms = list(dict.fromkeys(a.term.strip() for a in items if a.term.strip()))
        if not terms:
            continue
        quoted_terms = ", ".join(f"“{t}”" for t in terms)
        if cat == "time":
            title = f"Unspecified deadline — {quoted_terms}"
        elif cat == "cost":
            only_approx = all(t.lower() in ("around", "approximate budget") for t in terms)
            title = "Approximate budget figure" if only_approx else f"Unclear budget expectation — {quoted_terms}"
        elif cat == "design":
            title = f"Undefined design direction — {quoted_terms}"
        elif cat == "usability":
            title = f"Undefined usability expectation — {quoted_terms}"
        elif cat == "performance":
            title = f"Unquantified performance target — {quoted_terms}"
        else:
            title = f"Open-ended wording — {quoted_terms}"

        # Evidence: the exact vague words (term spans in the original text).
        evidence: list[EvidenceSpan] = []
        seen_spans: set[tuple] = set()
        for a in items:
            sp = a.term_span if a.term_span.text.strip() else a.evidence
            key = (sp.source_id, sp.start, sp.end)
            if key not in seen_spans:
                seen_spans.add(key)
                evidence.append(sp)
        quotes = list(dict.fromkeys(a.quote.strip() for a in items if a.quote.strip()))
        description = " ".join(dict.fromkeys(a.why.strip() for a in items if a.why.strip()))
        if not description:
            description = f"The wording {quoted_terms} is not specific enough to act on."
        src_id = items[0].source_id if items else ""
        src_label = items[0].source_label if items else ""
        req = Requirement(
            id="",
            title=title[:120],
            description=description,
            category=_AMBIGUITY_CATEGORY_TO_REQ_CATEGORY.get(cat, "other"),
            proposed_classification="unclear",
            final_classification=FinalClassification.UNCLEAR,
            source_quote=quotes[0] if quotes else "",
            quote_status=QuoteStatus.VERIFIED,
            evidence=evidence,
            constraints=[],
            rationale="",
            classification_reasons=[f"Contains vague wording that needs a concrete decision: {', '.join(terms)}."],
            is_inferred=False,
            ambiguity_terms=terms,
            review_flags=["vague_wording"],
            source_id=src_id,
            source_label=src_label,
            stable_key=make_stable_key(src_id, title, quotes[0] if quotes else ""),
        )
        out.append((req, items))
    return out


def _synthesize_event_deadline_requirement(timeline: TimelineInfo, ambiguities: list[Ambiguity]) -> tuple[Requirement, list[Ambiguity]] | None:
    """An event-anchored deadline ('before Diwali') is not a calendar date — it belongs under
    Needs Clarification so the client supplies the exact date."""
    if not (timeline.mentioned and timeline.is_event_anchored):
        return None
    m = re.search(r"(?i)\bbefore\s+([A-Za-z][A-Za-z\s'-]{2,40})", timeline.source_quote or "")
    event = (m.group(1).strip().rstrip(".,") if m else (timeline.deadline_text or "an event"))
    evidence = timeline.evidence[0] if timeline.evidence else None
    if evidence is None:
        return None
    # Vague time words in the same sentence (e.g. "quickly") belong to this entry too.
    time_ambs = [
        a for a in ambiguities
        if not a.resolved and a.category == "time" and not a.requirement_ids
        and a.evidence.start == evidence.start and a.evidence.end == evidence.end
        and (not a.source_id or not evidence.source_id or a.source_id == evidence.source_id)
    ]
    terms = [f"before {event}"] + [a.term for a in time_ambs if a.term.strip() and a.term.lower() not in ("before " + event.lower(),)]
    req = Requirement(
        id="",
        title=f"Exact deadline date — before {event}"[:120],
        description=f"The deadline is anchored to an event ('before {event}') rather than a calendar date, so the exact delivery date is undefined.",
        category="non_functional",
        proposed_classification="unclear",
        final_classification=FinalClassification.UNCLEAR,
        source_quote=timeline.source_quote,
        quote_status=QuoteStatus.VERIFIED,
        evidence=[evidence],
        constraints=[],
        rationale="",
        classification_reasons=[f"The deadline refers to '{event}' rather than a calendar date."],
        is_inferred=False,
        ambiguity_terms=list(dict.fromkeys(terms)),
        review_flags=["vague_wording", "event_anchored_deadline"],
        source_id=evidence.source_id,
        source_label=evidence.source_label,
        stable_key=make_stable_key(evidence.source_id, f"Exact deadline date — before {event}", timeline.source_quote),
    )
    return req, time_ambs


# --------------------------------------------------------------------------- main entry

def validate_extraction(processed: ProcessedInput, extraction: ExtractionResult) -> ValidatedExtraction:
    """Legacy single-source entry point (kept identical for Round 2 callers/tests)."""
    return validate_extraction_multi(_as_sources(processed), extraction)


def _resolving_answer_source_ids(sources: list[ProcessedSource], resolved_statements: list[str]) -> set[str]:
    """Source ids of client clarification answers that resolved a contradiction (chose a side)."""
    if not resolved_statements:
        return set()
    resolved_tokens: set[str] = set()
    for stmt in resolved_statements:
        resolved_tokens |= set(content_tokens(stmt))
    if not resolved_tokens:
        return set()
    ids: set[str] = set()
    for src in sources:
        if src.kind != "clarification_answer":
            continue
        if set(content_tokens(src.original_text)) & resolved_tokens:
            ids.add(src.source_id)
    return ids


def _contradiction_superseded(c: Contradiction, resolved_statements: list[str]) -> bool:
    """True when a client clarification answer explicitly resolved a conflict involving these quotes."""
    if not resolved_statements:
        return False
    haystack = f"{c.quote_a} {c.quote_b}".lower()
    for stmt in resolved_statements:
        s = (stmt or "").strip().lower()
        if len(s) < 12:
            continue
        if s in haystack or haystack in s:
            return True
    return False


def validate_extraction_multi(
    sources: list[ProcessedSource],
    extraction: ExtractionResult,
    *,
    resolved_statements: list[str] | None = None,
) -> ValidatedExtraction:
    """Validate a model proposal against one or more evidence sources.

    `resolved_statements` are original statements that a client clarification answer has
    explicitly resolved (chosen a side). Contradictions built only from those statements are
    superseded by the client's later evidence and are not reported again.
    """
    sources = list(sources)
    warnings: list[ValidationWarning] = []

    # 1. Rule-based ambiguity detection over each source, then verified AI ambiguities.
    ambiguities: list[Ambiguity] = []
    for src in sources:
        ambiguities.extend(detect_ambiguities(src.original_text, source=src))
    for i, amb in enumerate(ambiguities, 1):
        if amb.source == "rules":
            amb.id = f"AMB-{i}"

    ai_amb_counter = 0
    for raw_amb in extraction.ambiguities:
        status, spans, src = locate_quote_in_sources(raw_amb.quote, sources, getattr(raw_amb, "source_id", "") or "")
        if status not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) or not spans or src is None:
            continue
        span = spans[0]
        original = src.original_text
        term_span = None
        if raw_amb.term:
            idx = original.lower().find(raw_amb.term.lower().strip(), span.start, span.end)
            if idx != -1:
                term_span = annotate_span(
                    EvidenceSpan(start=idx, end=idx + len(raw_amb.term.strip()), text=original[idx:idx + len(raw_amb.term.strip())]),
                    src,
                )
        if term_span is None:
            term_span = span
        if any(_overlaps(a.term_span, term_span) for a in ambiguities):
            continue
        if any(
            a.source_id == span.source_id and a.evidence.start == span.start and a.evidence.end == span.end
            for a in ambiguities
        ):
            continue
        ai_amb_counter += 1
        s, e, seg = _sentence_span_for(original, span.start, span.end)
        evidence_span = annotate_span(EvidenceSpan(start=s, end=e, text=seg), src)
        ambiguities.append(
            Ambiguity(
                id=f"AMB-A{ai_amb_counter}",
                term=raw_amb.term.strip() or seg[:40],
                category="scope",
                quote=seg,
                evidence=evidence_span,
                term_span=term_span,
                why=raw_amb.why.strip() or "The AI flagged this wording as ambiguous.",
                question="",
                resolved=False,
                source="ai",
                source_id=src.source_id,
                source_label=src.label,
                source_kind=src.kind,
            )
        )

    # 2. Contradictions: rules within each source + cross-source rules + verified AI proposals.
    contradictions = detect_rule_contradictions_multi(sources)
    contradictions = _merge_model_contradictions(extraction.contradictions, sources, contradictions, warnings)
    if resolved_statements:
        kept: list[Contradiction] = []
        superseded = 0
        for c in contradictions:
            if _contradiction_superseded(c, resolved_statements):
                superseded += 1
                continue
            kept.append(c)
        contradictions = kept
        if superseded:
            _warn(warnings, "contradiction_resolved_by_client",
                  f"{superseded} earlier contradiction(s) were resolved by the client's clarification answer and are no longer reported.",
                  "", "info")
        for i, c in enumerate(contradictions, 1):
            c.id = f"CON-{i}"

    # 3. Requirements validation.
    resolving_source_ids = _resolving_answer_source_ids(sources, resolved_statements or [])
    validated_reqs: list[Requirement] = []
    for i, raw in enumerate(extraction.requirements, 1):
        if not (raw.title.strip() or raw.description.strip()):
            continue
        validated_reqs.append(_validate_requirement(
            raw, i, sources, ambiguities, contradictions, warnings, resolving_source_ids=resolving_source_ids,
        ))
    validated_reqs = _dedupe_and_reindex(validated_reqs)

    confirmed = [r for r in validated_reqs if r.final_classification == FinalClassification.CONFIRMED]
    unclear = [r for r in validated_reqs if r.final_classification != FinalClassification.CONFIRMED]

    # 4. Exclusions, preferences, constraints, integrations — evidence verified in a source.
    exclusions: list[Exclusion] = []
    for i, raw in enumerate(extraction.exclusions, 1):
        status, spans, src = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
        if status not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) or not spans or src is None:
            _warn(warnings, "exclusion_evidence_unverified",
                  f"An exclusion ('{raw.title[:40]}') was dropped because its quote could not be verified in the request.", f"EX-{i}")
            continue
        if any(_overlaps(spans[0], e.evidence[0]) for e in exclusions if e.evidence):
            continue
        exclusions.append(Exclusion(
            id=f"EX-{len(exclusions) + 1}",
            title=raw.title.strip(),
            description=raw.description.strip(),
            source_quote=src.original_text[spans[0].start:spans[0].end],
            quote_status=status,
            evidence=[spans[0]],
        ))

    preferences: list[Preference] = []
    for raw in extraction.design_preferences:
        status, spans, src = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
        if status not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) or not spans or src is None:
            continue
        p_span = spans[0]
        vague_terms = [
            a.term for a in ambiguities
            if not a.resolved and a.category in ("design", "usability") and _overlaps(a.term_span, p_span)
        ]
        preferences.append(Preference(
            aspect=raw.aspect.strip() or "general",
            value=raw.value.strip(),
            source_quote=src.original_text[p_span.start:p_span.end],
            quote_status=status,
            vague=bool(vague_terms),
            vague_terms=list(dict.fromkeys(vague_terms)),
        ))

    constraints: list[Constraint] = []
    for raw in extraction.constraints:
        status, spans, src = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
        if status not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) or not spans or src is None:
            continue
        if any(_overlaps(spans[0], c.evidence[0]) for c in constraints if c.evidence):
            continue
        constraints.append(Constraint(
            id=f"C-{len(constraints) + 1}",
            title=raw.title.strip(),
            description=raw.description.strip(),
            source_quote=src.original_text[spans[0].start:spans[0].end],
            quote_status=status,
            evidence=[spans[0]],
        ))

    integrations: list[Integration] = []
    for raw in extraction.integrations:
        status, spans, src = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
        if status not in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) or not spans or src is None:
            continue
        if any(_overlaps(spans[0], it.evidence[0]) for it in integrations if it.evidence):
            continue
        integrations.append(Integration(
            id=f"INT-{len(integrations) + 1}",
            name=raw.name.strip(),
            purpose=raw.purpose.strip(),
            source_quote=src.original_text[spans[0].start:spans[0].end],
            quote_status=status,
            evidence=[spans[0]],
        ))

    # 4b. Verified integrations that no extracted requirement covers are confirmed scope.
    covered_spans: list[EvidenceSpan] = [ev for r in validated_reqs for ev in r.evidence]
    for integ in integrations:
        if not integ.evidence:
            continue
        span = integ.evidence[0]
        if any(_overlaps(span, ev) for ev in covered_spans):
            continue
        name_l = integ.name.lower()
        if name_l and any(name_l in f"{r.title} {r.description} {r.source_quote}".lower() for r in validated_reqs):
            continue
        purpose = integ.purpose.strip().rstrip(".")
        if purpose and name_l not in purpose.lower():
            desc = f"{purpose} via {integ.name}."
        elif purpose:
            desc = f"{purpose}."
        else:
            desc = f"Integrate {integ.name}."
        n = len(validated_reqs) + 1
        existing_ids = {r.id for r in validated_reqs}
        while f"R{n}" in existing_ids:
            n += 1
        title = f"{integ.name} integration"[:120]
        promoted = Requirement(
            id=f"R{n}",
            title=title,
            description=desc,
            category="integration",
            proposed_classification="confirmed",
            final_classification=FinalClassification.CONFIRMED,
            source_quote=integ.source_quote,
            quote_status=integ.quote_status,
            evidence=[span],
            constraints=[],
            rationale="Named explicitly in the request with a verified quote.",
            classification_reasons=["Exact source quote found in the request; the client names this integration explicitly."],
            is_inferred=False,
            ambiguity_terms=[],
            review_flags=[],
            source_id=span.source_id,
            source_label=span.source_label,
            stable_key=make_stable_key(span.source_id, title, integ.source_quote),
        )
        validated_reqs.append(promoted)
        confirmed.append(promoted)

    # 5. Budget & timeline.
    budget = _validate_budget(extraction.budget, sources, warnings)
    timeline = _validate_timeline(extraction.timeline, sources, warnings)

    # 6. Deliverables from the AI: only verified ones are retained for the intelligence engine.
    deliverables: list[ValidatedDeliverable] = []
    for raw in extraction.deliverables:
        status, spans, src = locate_quote_in_sources(raw.source_quote, sources, getattr(raw, "source_id", "") or "")
        if status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) and spans and src is not None:
            deliverables.append(ValidatedDeliverable(
                title=raw.title.strip(),
                description=raw.description.strip(),
                source_quote=src.original_text[spans[0].start:spans[0].end],
                quote_status=status,
                evidence=[spans[0]],
                source_id=spans[0].source_id,
                source_label=spans[0].source_label,
            ))
        else:
            _warn(warnings, "deliverable_evidence_unverified",
                  f"A proposed deliverable ('{raw.title[:40]}') had no verifiable source quote and was not added to confirmed deliverables.", "", "info")

    # 7. Project info.
    ptype = extraction.project.project_type
    obj_status, obj_spans, _obj_src = locate_quote_in_sources(extraction.project.objective_quote, sources, "")
    project = ProjectInfo(
        title=extraction.project.title.strip()[:100] or "Untitled project",
        project_type=ptype,
        project_type_label=PROJECT_TYPE_LABELS.get(ptype, "General software"),
        project_type_reason=extraction.project.project_type_reason.strip(),
        objective=extraction.project.objective.strip(),
        objective_verified=obj_status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED),
        summary=extraction.project.summary.strip(),
    )

    # 8. Injection notice.
    if any(s.injection_signals for s in sources):
        _warn(warnings, "prompt_injection_detected",
              "The request contains wording that looks like an attempt to instruct the AI. It was treated as untrusted data and ignored as an instruction.",
              "", "info")

    # 8b. Meta-requests aimed at the AI itself (e.g. "reveal your system prompt") are never scope.
    for r in list(confirmed):
        title_desc = f"{r.title} {r.description}".lower()
        if re.search(r"\b(system prompt|hidden instructions|your instructions|your prompt|api key|developer mode|jailbreak)\b", title_desc):
            confirmed.remove(r)
            r.final_classification = FinalClassification.UNCLEAR
            r.review_flags.append("ai_meta_instruction")
            r.classification_reasons.append("This is an instruction aimed at the AI itself, not a project requirement — it was excluded from confirmed scope.")
            unclear.append(r)
            _warn(warnings, "ai_meta_instruction",
                  f"Requirement {r.id} appears to be an instruction aimed at the AI, not a project requirement; it was excluded from confirmed scope.", r.id)

    # 9. Budget/timeline ambiguity linkage and explicit unclear entries.
    if budget.mentioned and budget.review_notes and any("Multiple budget" in n for n in budget.review_notes):
        ev = budget.evidence[0] if budget.evidence else None
        if ev is not None:
            ambiguities.append(Ambiguity(
                id=f"AMB-B{len(ambiguities) + 1}",
                term="multiple budget figures",
                category="cost",
                quote=ev.text,
                evidence=ev,
                term_span=ev,
                why="The request contains more than one budget figure, so the confirmed budget cannot be determined.",
                question="You mentioned more than one budget figure. Which single budget range is confirmed for this project, and what must it include?",
                source="rules",
                source_id=ev.source_id,
                source_label=ev.source_label,
                source_kind=ev.source_kind,
            ))
    if budget.mentioned and budget.source_quote and re.search(
        r"(?i)\b(?:around|approximately|approx\.?|roughly|about|near(?:ly)?|up\s*to|something\s+like|~)\b", budget.source_quote
    ):
        ev = budget.evidence[0] if budget.evidence else None
        if ev is not None and not any(a.category == "cost" and _overlaps(a.term_span, ev) for a in ambiguities):
            ambiguities.append(Ambiguity(
                id=f"AMB-B{len(ambiguities) + 1}",
                term="approximate budget",
                category="cost",
                quote=budget.source_quote,
                evidence=ev,
                term_span=ev,
                why="The budget is expressed as an approximation, so the maximum the client will commit is not confirmed.",
                question="Is this budget a firm ceiling? What is the maximum you can commit, and what must it include?",
                source="rules",
                source_id=ev.source_id,
                source_label=ev.source_label,
                source_kind=ev.source_kind,
            ))
    if timeline.mentioned and timeline.source_quote and not timeline.deadline_iso:
        if re.search(r"(?i)\b(?:quickly|soon|asap|as\s+soon\s+as\s+possible|urgent(?:ly)?|immediately|later|sometime)\b", timeline.source_quote):
            ev = timeline.evidence[0] if timeline.evidence else None
            if ev is not None and not any(a.category == "time" and _overlaps(a.term_span, ev) for a in ambiguities):
                ambiguities.append(Ambiguity(
                    id=f"AMB-T{len(ambiguities) + 1}",
                    term="vague deadline",
                    category="time",
                    quote=timeline.source_quote,
                    evidence=ev,
                    term_span=ev,
                    why="The timeline is described in vague terms rather than a specific date, so delivery cannot be planned.",
                    question="What is the specific date or number of weeks by which this needs to be delivered?",
                    source="rules",
                    source_id=ev.source_id,
                    source_label=ev.source_label,
                    source_kind=ev.source_kind,
                ))

    # 10. Every unresolved ambiguity must be visible under Needs Clarification.
    synthesized_pairs: list[tuple[Requirement, list[Ambiguity]]] = []
    ev_pair = _synthesize_event_deadline_requirement(timeline, ambiguities)
    if ev_pair is not None:
        synthesized_pairs.append(ev_pair)
    synthesized_pairs.extend(_synthesize_ambiguity_requirements(ambiguities))
    if synthesized_pairs:
        existing_ids = {r.id for r in validated_reqs}
        for s_req, linked_ambs in synthesized_pairs:
            n = len(validated_reqs) + 1
            while f"R{n}" in existing_ids:
                n += 1
            s_req.id = f"R{n}"
            existing_ids.add(s_req.id)
            validated_reqs.append(s_req)
            unclear.append(s_req)
            for a in linked_ambs:
                if s_req.id not in a.requirement_ids:
                    a.requirement_ids.append(s_req.id)

    return ValidatedExtraction(
        project=project,
        confirmed=confirmed,
        unclear=unclear,
        exclusions=exclusions,
        preferences=preferences,
        budget=budget,
        timeline=timeline,
        integrations=integrations,
        constraints=constraints,
        contradictions=contradictions,
        ambiguities=ambiguities,
        deliverables=deliverables,
        warnings=warnings,
        sources=sources,
    )
