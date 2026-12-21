"""Lexicons and rule data used by the deterministic validation engine.

These rules are deliberately transparent and rule-based. They do NOT claim
comprehensive semantic understanding; they catch common, well-known patterns.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class VagueTerm:
    key: str
    pattern: re.Pattern[str]
    category: str
    why: str
    question: str
    context_resolvable: bool  # can a concrete measure/reference in the same sentence resolve it?


def _p(expr: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w-])(?:{expr})(?![\w-])")


VAGUE_TERMS: list[VagueTerm] = [
    # --- Visual / design taste ---
    VagueTerm("modern", _p(r"modern(?:-looking)?"), "design",
              "'Modern' is a matter of taste — different people mean minimal, bold, corporate or playful.",
              "What does 'modern' mean for your brand? Share 2–3 reference websites or describe the visual style you have in mind.", True),
    VagueTerm("premium", _p(r"premium(?:-looking)?"), "design",
              "'Premium' describes a feeling, not a specification — it can mean anything from luxury imagery to refined typography.",
              "What should feel 'premium' about the design — can you share examples of brands or websites whose look you admire?", True),
    VagueTerm("professional", _p(r"professional(?:-looking)?"), "design",
              "'Professional' is subjective; the visual direction it implies is undefined.",
              "What does a 'professional' look mean to you — clean and corporate, bold and creative, or something else?", True),
    VagueTerm("clean", _p(r"clean(?:-looking)?"), "design",
              "'Clean' is subjective and could mean minimal layout, simple colours or uncluttered content.",
              "When you say 'clean', do you mean a minimal layout, a limited colour palette, or less content on each page?", True),
    VagueTerm("attractive", _p(r"attractive|beautiful|stunning|gorgeous|eye-catching|good-looking|good looking|nice-looking|nice looking"), "design",
              "Aesthetic words like this do not define an actionable design direction.",
              "Can you share 2–3 websites you find attractive so we can align on the visual direction?", True),
    VagueTerm("sleek", _p(r"sleek|classy|elegant|stylish|trendy|fancy|cool-looking|amazing|impressive|world-class|cutting-edge|state-of-the-art|high-quality|high quality|top-notch"), "design",
              "This is a subjective quality word without a measurable or visual definition.",
              "What specifically should look high-quality or impressive — can you point to a reference you like?", True),
    VagueTerm("minimal", _p(r"minimal(?:ist)?"), "design",
              "'Minimal' can mean many different levels of simplicity and whitespace.",
              "How minimal should the design be — for example, how many sections should the home page have?", True),
    VagueTerm("nice", _p(r"nice|great-looking|good design|great design|amazing design"), "design",
              "General praise words do not specify a design direction.",
              "What would make the design feel 'great' to you? A reference site or two would help.", True),
    # --- Usability ---
    VagueTerm("user-friendly", _p(r"user[\s-]?friendly|easy to use|easy-to-use|easy to navigate|intuitive|hassle[\s-]?free|seamless|smooth"), "usability",
              "Ease-of-use is not defined; the target users and key tasks are unspecified.",
              "Who are the main users and what are the 2–3 key tasks they must complete easily?", True),
    VagueTerm("simple", _p(r"simple|straightforward|easy"), "usability",
              "'Simple' could refer to the design, the technology, the content, or the workflow.",
              "When you say 'simple', do you mean a simple visual design, a simple admin workflow, or fewer features?", True),
    VagueTerm("convenient", _p(r"convenient|comfortable to use|friendly"), "usability",
              "Convenience is subjective and needs a concrete user workflow.",
              "Which workflow needs to be more convenient, and what does a good experience look like for it?", True),
    # --- Performance / scale ---
    VagueTerm("fast", _p(r"fast(?:-loading)?|quick|speedy|lightning[\s-]?fast|blazing"), "performance",
              "'Fast' has no target; page-load, API response and search speed are different goals.",
              "What does 'fast' mean numerically — for example, pages loading in under 2 seconds or search returning in under 500 ms?", True),
    VagueTerm("quickly", _p(r"quickly|rapidly|at the earliest"), "time",
              "'Quickly' is not a deadline; it does not define when delivery is expected.",
              "What is the specific date or number of weeks by which this needs to be delivered?", True),
    VagueTerm("scalable", _p(r"scalable|scale easily|high[\s-]?traffic|heavy traffic|handle growth|future[\s-]?proof"), "performance",
              "'Scalable' needs numbers — concurrent users, data volume and growth expectations.",
              "How many users or visitors do you expect at launch, and what growth should the system handle in the first year?", True),
    VagueTerm("robust", _p(r"robust|reliable|high(?:ly)? available|stable|secure|highly secure|bulletproof"), "performance",
              "Reliability and security expectations need concrete targets (uptime, compliance, data sensitivity).",
              "What reliability or security standard is required — for example, uptime target, payment security, or handling personal data?", True),
    VagueTerm("optimized", _p(r"optimi[sz]ed|seo[\s-]?friendly|seo[\s-]?optimi[sz]ed|well[\s-]?optimi[sz]ed"), "performance",
              "'Optimised' does not say which metric or search terms matter.",
              "Which search terms or performance metrics should be optimised, and what does success look like?", True),
    # --- Cost ---
    VagueTerm("affordable", _p(r"affordable|cheap|budget[\s-]?friendly|low[\s-]?cost|economical|inexpensive|pocket[\s-]?friendly|reasonable(?:ly priced)?|best price"), "cost",
              "Affordability is relative; without a figure or ceiling the budget cannot be planned.",
              "What is the maximum budget you have in mind for this project?", True),
    VagueTerm("around", _p(r"around|approximately|approx\.?|roughly|about|in the range of|something like|ballpark|near(?:ly)?\s+\d"), "cost",
              "An approximate figure ('around') is not a firm budget and affects how scope is planned.",
              "Is the budget a firm ceiling? What is the maximum you can commit, and what must be included within it?", False),
    VagueTerm("within_budget", _p(r"within (?:my |our )?budget|as cheap as possible|minimum cost|lowest price"), "cost",
              "No budget figure is given.",
              "What is the exact budget range available for this project?", False),
    # --- Time ---
    VagueTerm("asap", _p(r"asap|as soon as possible|urgent(?:ly)?|immediately|right away|at once"), "time",
              "'ASAP' is not a date; it cannot be planned, priced or tested against.",
              "What is the earliest realistic launch date, and is there a specific event or reason driving the urgency?", True),
    VagueTerm("soon", _p(r"soon|shortly|in the near future|in no time|later this (?:month|year)"), "time",
              "'Soon' does not define a deadline.",
              "By which specific date do you need the project delivered?", True),
    VagueTerm("vague_duration", _p(r"(?:a )?few (?:days|weeks|months)|(?:a )?couple of (?:days|weeks|months)|sometime|whenever(?: possible)?|flexible timeline|no (?:real )?rush|not urgent"), "time",
              "An approximate or open-ended duration needs a concrete delivery date.",
              "What exact date would you like the project live, and is that date fixed?", True),
    # --- Scope ---
    VagueTerm("etc", _p(r"etc\.?|et cetera|and so on|and more|and stuff|and other things|and all that|or something|something like that|and everything"), "scope",
              "An open-ended list ('etc.') hides undefined features that could expand scope later.",
              "Can you list the exact features you want instead of 'etc.' so the scope is complete?", False),
    VagueTerm("some", _p(r"lots of|plenty of|a lot of|many(?: pages| features| products)?|several|various|some(?: pages| features| products)?|things like|such as"), "scope",
              "Unquantified quantities ('some', 'many', 'various') leave the amount of work undefined.",
              "How many pages/features/products are needed, or can you give a specific list?", False),
    VagueTerm("similar", _p(r"similar to|like that|something similar|inspired by"), "scope",
              "'Similar to' is only actionable if the reference is named and the matching elements are specified.",
              "Which exact website or product are you referring to, and what should be copied or adapted from it?", False),
    VagueTerm("maybe", _p(r"maybe|probably|not sure|i think|i guess|possibly|might (?:want|need)|perhaps"), "scope",
              "Tentative language means the requirement is not yet a decision.",
              "Is this something you definitely want included in the first version, or is it optional?", False),
]

# Concrete qualifier that resolves context-dependent vague terms in the same sentence.
MEASURE_RE = re.compile(
    r"(?i)(\b\d+(?:[.,]\d+)?\s*(?:k|%|percent|sec(?:ond)?s?|ms|milliseconds?|min(?:ute)?s?|hours?|days?|weeks?|months?|users?|visitors?|requests?|pages?|products?|items?|concurrent)\b"
    r"|\b(?:under|below|less than|within|at most|no more than|max(?:imum)?|upto|up to|by)\s+(?:₹|rs\.?|inr|\$|usd|€|£)?\s*\d"
    r"|₹\s*\d|rs\.?\s*\d|\$\s*\d|\b\d[\d,]*\s*(?:rupees|inr|usd|dollars))"
)
# Category-specific measures so a budget figure in a sentence does not "resolve" a vague speed or
# timeline word in the same sentence (e.g. "budget around 50k and we need it quickly").
COST_MEASURE_RE = re.compile(
    r"(?i)(₹\s*\d|rs\.?\s*\d|\$\s*\d|\b\d[\d,.]*\s*(?:k|thousand|lakhs?|lacs?|crores?|rupees|inr|usd|dollars)\b"
    r"|\b(?:under|below|less than|at most|no more than|max(?:imum)?|up to|upto|within)\s+(?:₹|rs\.?|\$|inr|usd)?\s*\d)"
)
TIME_MEASURE_RE = re.compile(
    r"(?i)(\b(?:by|before|on|until|till)\s+(?:the\s+)?(?:\d{1,2}(?:st|nd|rd|th)?\s+)?(?:january|february|march|april|may|june|july|august|september|october|november|december|next\s+\w+|this\s+\w+|end\s+of\s+\w+|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\b"
    r"|\b(?:within|in|for)\s+\d+\s*(?:days?|weeks?|months?|years?)\b"
    r"|\b\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)(?:\s+\d{4})?\b"
    r"|\b(?:same day|next day|24 hours?|48 hours?)\b)"
)
PERFORMANCE_MEASURE_RE = re.compile(
    r"(?i)(\b\d+(?:[.,]\d+)?\s*(?:%|percent|sec(?:ond)?s?|ms|milliseconds?|min(?:ute)?s?|users?|visitors?|requests?|concurrent|rps|qps)\b"
    r"|\b(?:under|below|less than|at most|no more than|within)\s+\d+(?:[.,]\d+)?\s*(?:sec(?:ond)?s?|ms|milliseconds?|min(?:ute)?s?|users?|visitors?|requests?)\b"
    r"|\b\d+\s*(?:k|thousand|million|lakh)\s+(?:users?|visitors?|requests?)\b)"
)
REFERENCE_RE = re.compile(r"(?i)\b(?:like|similar to|inspired by|reference|copy the style of)\s+[A-Z][\w.]+|\b[a-z0-9-]+\.(?:com|in|io|co|org|net|app)\b")

NEGATION_RE = re.compile(
    r"(?i)\b(?:no|not|never|without|none|nothing|neither|nor|don'?t|doesn'?t|didn'?t|won'?t|wouldn'?t|shouldn'?t|"
    r"can'?t|cannot|couldn'?t|isn'?t|aren'?t|wasn'?t|except|excluding|exclude|excluded|avoid|skip|omit|out of scope|"
    r"do not|does not|will not|should not|must not|rather than|instead of)\b"
)

# Words too generic to treat as the object of a negation.
GENERIC_OBJECT_TOKENS = frozenset(
    "customers customer users user people clients client anyone someone visitors visitor website site app application "
    "project business company page pages thing things want need like also just very really please make build create "
    "have has with from that this they them their there here able able".split()
)

# --- Contradiction rule patterns ---
PAYMENT_POSITIVE_RE = re.compile(
    r"(?i)\b(?:online\s+payments?|payment\s+gateway|accept(?:ing)?\s+payments?|pay\s+(?:online|via|through|using|with|by)|"
    r"checkout|razorpay|stripe|paypal|upi|credit\s*card|debit\s*card|net\s*banking|card\s+payments?|e[\s-]?wallet)\b"
)
PAYMENT_BLOCK_RE = re.compile(
    r"(?i)(?:\b(?:should\s+not|shouldn'?t|must\s+not|mustn'?t|cannot|can'?t|won'?t|will\s+not|do\s+not|don'?t)\b[^.!?\n]{0,45}\bpay\b"
    r"|\b(?:no|without|avoid|disable|remove)\s+(?:any\s+)?(?:online\s+)?payments?\b"
    r"|\bno\s+online\s+payment"
    r"|\bcash\s+on\s+delivery\s+only\b|\bonly\s+cash\s+on\s+delivery\b|\bcod\s+only\b|\bpay\s+on\s+delivery\s+only\b"
    r"|\bnot\s+accept\s+(?:online\s+)?payments?\b|\bpayments?\s+(?:is|are)\s+not\s+(?:needed|required|wanted)\b"
    r"|\borders?\s+(?:only\s+)?(?:via|through|on)\s+whatsapp\b[^.!?\n]{0,30}\b(?:not|no|without)\b[^.!?\n]{0,20}\bpay)"
)
ACCOUNT_POSITIVE_RE = re.compile(
    r"(?i)\b(?:user\s+accounts?|customer\s+accounts?|user\s+registration|user\s+login|sign\s*up|sign\s*in|"
    r"create\s+(?:an?\s+|their\s+own\s+)?accounts?|have\s+(?:an?\s+|their\s+own\s+)?accounts?|"
    r"with\s+(?:an?\s+|their\s+own\s+)?accounts?|account\s+creation|login\s+system|"
    r"members?\s+area|user\s+dashboard|customer\s+dashboard|my\s+account|profile\s+page)\b"
)
ACCOUNT_BLOCK_RE = re.compile(
    r"(?i)(?:\b(?:no|without|don'?t|do\s+not|not|never)\b[^.!?\n]{0,25}\b(?:user\s+accounts?|customer\s+accounts?|logins?|sign\s*ups?|registration|accounts?)\b"
    r"|\bno\s+registration\b|\bguest\s+checkout\s+only\b|\bdon'?t\s+need\s+(?:user\s+)?accounts?\b)"
)
URGENT_RE = re.compile(r"(?i)\b(?:urgent(?:ly)?|asap|as soon as possible|immediately|fixed deadline|hard deadline|strict deadline|must\s+(?:be\s+)?(?:launched|delivered|live|ready)\s+by|no\s+delay)\b")
FLEXIBLE_RE = re.compile(r"(?i)\b(?:no\s+rush|no\s+hurry|not\s+urgent|flexible\s+(?:timeline|deadline|date)|whenever|take\s+(?:your|our)\s+time|no\s+(?:fixed|hard)\s+deadline|anytime|no\s+time\s+pressure)\b")
NO_WEBSITE_RE = re.compile(r"(?i)\b(?:no\s+website|don'?t\s+(?:want|need)\s+(?:a\s+)?website|website\s+(?:is\s+)?not\s+(?:needed|required)|without\s+(?:a\s+)?website|not\s+(?:a\s+)?website)\b")
WEBSITE_POSITIVE_RE = re.compile(r"(?i)\b(?:build|create|design|develop|redesign|make|need|want)\b[^.!?\n]{0,25}\bwebsite\b|\bwebsite\s+(?:with|should|must|that|for|where)\b")
NO_APP_RE = re.compile(r"(?i)\b(?:no\s+(?:mobile\s+)?app|don'?t\s+(?:want|need)\s+(?:a\s+|an\s+)?(?:mobile\s+)?app|app\s+(?:is\s+)?not\s+(?:needed|required)|without\s+(?:a\s+|an\s+)?(?:mobile\s+)?app)\b")
APP_POSITIVE_RE = re.compile(r"(?i)\b(?:mobile\s+app|android\s+app|ios\s+app|flutter\s+app|react\s+native\s+app|play\s+store|app\s+store|build\s+(?:a\s+|an\s+)?app)\b")

BUDGET_CUE_RE = re.compile(
    r"(?i)(?:₹\s*[\d,]+|rs\.?\s*[\d,]+|\binr\s*[\d,]+|\$\s*[\d,]+|\b\d[\d,.]*\s*(?:k|thousand|lakhs?|lacs?|crores?)\b|"
    r"\b(?:budget|price|cost|quote|pay|spend|invest)\b[^.!?\n]{0,30}(?:₹|rs\.?|\$|inr|\d))"
)
TIMELINE_CUE_RE = re.compile(
    r"(?i)\b(?:deadline|by\s+(?:the\s+)?(?:end\s+of\s+)?(?:january|february|march|april|may|june|july|august|september|october|november|december|\d{1,2}(?:st|nd|rd|th)?|next\s+\w+|this\s+\w+)|"
    r"within\s+\d+\s+(?:days?|weeks?|months?)|in\s+\d+\s+(?:days?|weeks?|months?)|"
    r"by\s+\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|launch(?:ing)?\s+(?:on|by|in)|go\s+live\s+(?:on|by|in)|"
    r"before\s+(?:diwali|christmas|new\s+year|eid|holi|summer|winter|monsoon|the\s+festive\s+season|next\s+month|end\s+of)|"
    r"asap|as soon as possible|urgent(?:ly)?|next\s+(?:week|month|quarter)|\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december))\b"
)
