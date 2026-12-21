"""Phase 5 — Requirement intelligence engine.

Compares validated requirements against project-type JSON templates and produces:
- the applicable template + project type (checked against deterministic keyword scoring),
- MissingDecision items for applicable decisions that confirmed scope does not cover,
- optional Recommendations kept separate from confirmed scope,
- priority adjustments driven by template priority_rules.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.schemas.analysis import (
    MissingDecision,
    Priority,
    Recommendation,
    Requirement,
)
from app.services.validation_engine import ValidatedExtraction

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
TEMPLATE_KEYS = ["business_website", "ecommerce", "mobile_app", "saas", "ai_application", "general_software"]
_PRIORITY_ORDER = {Priority.BLOCKER: 0, Priority.HIGH: 1, Priority.MEDIUM: 2}


@lru_cache(maxsize=1)
def load_templates() -> dict[str, dict[str, Any]]:
    templates: dict[str, dict[str, Any]] = {}
    for key in TEMPLATE_KEYS:
        path = TEMPLATE_DIR / f"{key}.json"
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        data["_compiled"] = {
            "applicability": [re.compile(rf"(?i)(?<![\w-]){re.escape(k)}(?![\w-])") for k in data.get("applicability", [])],
        }
        templates[key] = data
    return templates


def _kw_pattern(keyword: str) -> re.Pattern[str]:
    # Match keyword as a phrase, allowing simple plural/ing suffix for the final word.
    escaped = re.escape(keyword.strip())
    return re.compile(rf"(?i)(?<![\w-]){escaped}(?:s|es|ing|ed)?(?![\w-])")


def _contains_any(text: str, keywords: list[str]) -> list[str]:
    hits: list[str] = []
    for kw in keywords or []:
        if not kw.strip():
            continue
        if _kw_pattern(kw).search(text):
            hits.append(kw)
    return hits


def score_templates(text: str, templates: dict[str, dict[str, Any]]) -> dict[str, int]:
    scores: dict[str, int] = {}
    for key, tpl in templates.items():
        matched: set[str] = set()
        for pat in tpl["_compiled"]["applicability"]:
            if pat.search(text):
                matched.add(pat.pattern)
        scores[key] = len(matched)
    return scores


def choose_project_type(ai_type: str, text: str, templates: dict[str, dict[str, Any]]) -> tuple[str, str, str]:
    """Return (template_key, label, reason). Uses the AI proposal unless deterministic scoring
    strongly contradicts it."""
    scores = score_templates(text, templates)
    ai_type = ai_type if ai_type in templates else "general_software"
    best_key = max(scores, key=lambda k: scores[k])
    best_score = scores[best_key]
    ai_score = scores.get(ai_type, 0)

    if best_key != ai_type and best_score >= 2 and ai_score == 0 and best_score - ai_score >= 2:
        tpl = templates[best_key]
        reason = f"Classified as {tpl['name']} from request signals ({best_score} category indicators); the AI proposed '{templates[ai_type]['name']}'."
        return best_key, tpl["name"], reason

    tpl = templates[ai_type]
    if best_key == ai_type:
        reason = f"Matches {tpl['name']} signals ({best_score} category indicators)."
    else:
        reason = f"AI proposed {tpl['name']}; request signals also fit other categories."
    return ai_type, tpl["name"], reason


@dataclass
class _CoverageContext:
    confirmed_text: str            # lowercased confirmed requirement titles + descriptions + quotes
    excluded_text: str             # lowercased exclusions + negated statements in unclear
    integration_text: str
    constraint_text: str
    preference_text: str
    confirmed_reqs: list[Requirement]
    raw_text: str


def _decision_covered(decision: dict[str, Any], ctx: _CoverageContext) -> tuple[bool, list[str]]:
    """A decision is covered when confirmed scope explicitly addresses it, or when the client
    explicitly excluded it."""
    keywords = decision.get("match_keywords", [])
    # 1. Explicit exclusion counts as decided (out of scope) — do not ask again.
    if _contains_any(ctx.excluded_text, keywords):
        return True, []
    # 2. Confirmed requirement, integration, constraint or preference covers it.
    combined = " ".join([ctx.confirmed_text, ctx.integration_text, ctx.constraint_text, ctx.preference_text])
    hits = _contains_any(combined, keywords)
    if hits:
        related = [
            r.id for r in ctx.confirmed_reqs
            if _contains_any(f"{r.title} {r.description} {r.source_quote}", keywords)
        ]
        return True, related
    return False, []


def _decision_applies(decision: dict[str, Any], raw_text: str) -> bool:
    cond = decision.get("applies_when")
    if not cond:
        return True
    any_kw = cond.get("any_keywords", [])
    return bool(_contains_any(raw_text, any_kw))


def _effective_priority(decision: dict[str, Any], confirmed_text: str, tpl: dict[str, Any]) -> Priority:
    priority = Priority(decision.get("priority", "medium"))
    for rule in tpl.get("priority_rules", []):
        if rule.get("decision") != decision.get("key"):
            continue
        if _contains_any(confirmed_text, rule.get("when_confirmed_any", [])):
            rule_priority = Priority(rule.get("priority", "medium"))
            if _PRIORITY_ORDER[rule_priority] < _PRIORITY_ORDER[priority]:
                priority = rule_priority
    return priority


def _suggested_question(decision: dict[str, Any], priority: Priority) -> str:
    q = decision.get("question", "").strip()
    if q:
        return q
    title = decision.get("title", decision.get("key", "this decision"))
    return f"How should {title.lower()} work for this project?"


def analyze_gaps(
    validated: ValidatedExtraction,
    original_text: str,
    templates: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare validated requirements against the applicable template.

    Returns a dict with: template_key, template_name, project_type_reason,
    missing_decisions, recommendations, covered_decision_keys.
    """
    templates = templates or load_templates()
    template_key, template_name, type_reason = choose_project_type(validated.project.project_type, original_text, templates)
    tpl = templates[template_key]

    confirmed_text = " ".join(
        f"{r.title} {r.description} {r.source_quote}" for r in validated.confirmed
    ).lower()
    excluded_text = " ".join(
        [f"{e.title} {e.description} {e.source_quote}" for e in validated.exclusions]
        + [f"{r.title} {r.description} {r.source_quote}" for r in validated.unclear if "negated_statement_as_requirement" in r.review_flags]
    ).lower()
    integration_text = " ".join(f"{i.name} {i.purpose} {i.source_quote}" for i in validated.integrations).lower()
    constraint_text = " ".join(f"{c.title} {c.description} {c.source_quote}" for c in validated.constraints).lower()
    preference_text = " ".join(f"{p.aspect} {p.value}" for p in validated.preferences).lower()

    ctx = _CoverageContext(
        confirmed_text=confirmed_text,
        excluded_text=excluded_text,
        integration_text=integration_text,
        constraint_text=constraint_text,
        preference_text=preference_text,
        confirmed_reqs=validated.confirmed,
        raw_text=original_text,
    )

    missing: list[MissingDecision] = []
    covered_keys: list[str] = []
    seen_titles: set[str] = set()

    for decision in tpl.get("decisions", []):
        if not _decision_applies(decision, original_text):
            continue
        covered, related = _decision_covered(decision, ctx)
        if covered:
            covered_keys.append(decision["key"])
            continue
        priority = _effective_priority(decision, confirmed_text, tpl)
        # Decisions that depend on another missing decision keep their priority unless it is lower
        title = decision["title"]
        if title.lower() in seen_titles:
            continue
        seen_titles.add(title.lower())
        missing.append(
            MissingDecision(
                id="",
                key=decision["key"],
                title=title,
                category=decision.get("category", "functional"),
                description=decision.get("description", ""),
                why_it_matters=decision.get("why_it_matters", ""),
                priority=priority,
                suggested_question=_suggested_question(decision, priority),
                related_requirement_ids=related,
                source="template",
            )
        )

    # --- Validation-sourced missing decisions: budget and timeline -------------
    if not validated.budget.mentioned:
        missing.append(
            MissingDecision(
                id="",
                key="budget_range",
                title="Budget range",
                category="commerce",
                description="No budget, price range or cost ceiling is stated in the request.",
                why_it_matters="Without a budget range the scope cannot be sized to what the client can invest, and proposals risk mismatched expectations.",
                priority=Priority.HIGH,
                suggested_question="What budget range have you set aside for this project, and what must be included within it?",
                related_requirement_ids=[],
                source="validation",
            )
        )
    if not validated.timeline.mentioned:
        missing.append(
            MissingDecision(
                id="",
                key="timeline_deadline",
                title="Delivery timeline",
                category="timeline",
                description="No deadline, launch date or duration is stated in the request.",
                why_it_matters="The delivery date decides sequencing, team size and whether the scope fits the available time.",
                priority=Priority.HIGH,
                suggested_question="When do you need the project launched, and is that date fixed or flexible?",
                related_requirement_ids=[],
                source="validation",
            )
        )

    # Sort: blocker -> high -> medium, preserving template order within a priority
    missing.sort(key=lambda d: _PRIORITY_ORDER[d.priority])
    for i, d in enumerate(missing, 1):
        d.id = f"MD-{i}"

    # --- Optional recommendations (never mixed into confirmed scope) ----------
    recommendations: list[Recommendation] = []
    rec_counter = 0
    for rec in tpl.get("recommendations", []):
        cond = rec.get("applies_when")
        if cond and not _contains_any(original_text, cond.get("any_keywords", [])):
            continue
        # Skip if already confirmed in scope
        if _contains_any(confirmed_text, rec.get("match_keywords", [])):
            continue
        # Skip if explicitly excluded
        if _contains_any(excluded_text, rec.get("match_keywords", [])):
            continue
        rec_counter += 1
        recommendations.append(
            Recommendation(
                id=f"REC-{rec_counter}",
                title=rec.get("title", "Recommendation"),
                description=rec.get("description", ""),
                category="recommendation",
                priority=Priority(rec.get("priority", "medium")),
                rationale=rec.get("rationale", ""),
                related_decision_id="",
            )
        )

    return {
        "template_key": template_key,
        "template_name": template_name,
        "project_type_reason": type_reason,
        "missing_decisions": missing,
        "recommendations": recommendations,
        "covered_decision_keys": covered_keys,
    }
