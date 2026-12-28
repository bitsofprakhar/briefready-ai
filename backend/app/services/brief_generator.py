"""Phase 7 — Structured client brief generation.

The brief is assembled deterministically from VALIDATED data and is written to be read by the
CLIENT. It contains only what is agreed and what still needs a decision:

- confirmed requirements (short description + verified quote),
- items that need clarification (vague wording, approximations, unspecified dates),
- contradictions, explicit exclusions, missing decisions, confirmed deliverables, prioritised
  questions and clearly-labelled optional recommendations.

Internal validation diagnostics (token-match warnings, unsupported-word lists, evidence status
codes, AI reasoning) stay in the analysis workspace and are never written into the client brief.

Confirmed deliverables come only from confirmed scope; unresolved decisions stay visible.
"""
from __future__ import annotations

import re

from app.schemas.analysis import (
    BudgetInfo,
    ClarificationQuestion,
    Constraint,
    Contradiction,
    Deliverable,
    Exclusion,
    Integration,
    MissingDecision,
    Preference,
    ProjectInfo,
    Recommendation,
    Requirement,
    TimelineInfo,
)

_PRIORITY_LABEL = {"blocker": "Blocker", "high": "High", "medium": "Medium"}
# Human-readable source labels for the client-facing brief (never internal kind codes).
_SOURCE_KIND_LABEL = {
    "text": "Original client request",
    "original_request": "Original client request",
    "document_source": "Uploaded document",
    "pdf": "Uploaded PDF",
    "docx": "Uploaded Word document",
    "image": "Uploaded screenshot (text extracted with OCR)",
    "transcript": "Uploaded transcript",
    "clarification_answer": "Client clarification",
}
_CATEGORY_LABEL = {
    "functional": "Functional",
    "non_functional": "Non-functional",
    "content": "Content",
    "design": "Design",
    "technical": "Technical",
    "integration": "Integration",
    "commerce": "Commerce",
    "authentication": "Authentication",
    "admin": "Admin",
    "seo_marketing": "SEO & marketing",
    "legal_compliance": "Legal & compliance",
    "other": "Other",
}

def _clean(text: str) -> str:
    return " ".join((text or "").split())


def _sentence(text: str) -> str:
    t = _clean(text)
    if not t:
        return ""
    if t[-1] not in ".!?…":
        t += "."
    return t


def _quote(text: str) -> str:
    t = _clean(text).replace("\n", " ")
    if len(t) > 220:
        t = t[:217].rstrip() + "…"
    return f"> “{t}”"


def _inline_quote(text: str) -> str:
    t = _clean(text).replace("\n", " ")
    if len(t) > 220:
        t = t[:217].rstrip() + "…"
    return f"“{t}”"


def _first_sentence(text: str, limit: int = 220) -> str:
    t = _clean(text)
    if not t:
        return ""
    for sep in (". ", "! ", "? "):
        idx = t.find(sep)
        if 20 < idx < limit:
            return t[: idx + 1].strip()
    if len(t) > limit:
        return t[: limit - 1].rstrip() + "…"
    return t


# --------------------------------------------------------------------------- deliverables

_CLIENT_SUPPLIED_RE = re.compile(
    r"(?i)(?:"
    r"client[\s-]+(?:will\s+)?(?:provide|supply|provides|supplies)"
    r"|(?:will\s+be\s+)?(?:provided|supplied)\s+by\s+the\s+client"
    r"|(?:client|self)[\s-]+(?:provided|supplied)"
    r"|will\s+(?:provide|supply)\s+(?:all\s+)?(?:the\s+)?(?:text|photos?|images?|content|copy)"
    r"|client\s+will\s+provide"
    r")"
)


def _is_client_supplied_content(title: str, description: str) -> bool:
    """True when the item describes content the CLIENT will supply (an input, not a deliverable)."""
    return bool(_CLIENT_SUPPLIED_RE.search(f"{title}. {description}"))


def build_deliverables(
    validated_deliverables: list,
    confirmed: list[Requirement],
    exclusions: list[Exclusion],
) -> list[Deliverable]:
    """Deliverables are built ONLY from confirmed scope.

    Requirements that merely record the client's own inputs (e.g. "We will provide all text
    and photos") are scope constraints, not things the team delivers, so they are not listed
    as deliverables.
    """
    excluded_tokens = " ".join(f"{e.title} {e.source_quote}" for e in exclusions).lower()
    out: list[Deliverable] = []

    def _related(text: str) -> list[str]:
        from app.utils.text import content_tokens
        toks = set(content_tokens(text))
        rel: list[str] = []
        for r in confirmed:
            rt = set(content_tokens(f"{r.title} {r.description}"))
            if toks & rt:
                rel.append(r.id)
        return rel[:4]

    for item in validated_deliverables:
        title = _clean(item.title)
        if not title:
            continue
        if title.lower() in excluded_tokens:
            continue
        if _is_client_supplied_content(title, item.description):
            continue
        related = _related(f"{title} {item.description} {item.source_quote}")
        if not related:
            for r in confirmed:
                if item.source_quote and (item.source_quote.lower() in r.source_quote.lower() or r.source_quote.lower() in item.source_quote.lower()):
                    related = [r.id]
                    break
        # A deliverable with no anchor in confirmed scope is never included.
        if not related:
            continue
        out.append(
            Deliverable(
                id="",
                title=title,
                description=_clean(item.description),
                included=True,
                source_requirement_ids=related,
                note="",
            )
        )

    # Ensure every confirmed functional/deliverable-type requirement is represented.
    covered_req_ids = {rid for d in out for rid in d.source_requirement_ids}
    for r in confirmed:
        if r.id in covered_req_ids:
            continue
        if r.category in ("design", "non_functional", "seo_marketing", "legal_compliance", "other"):
            continue
        if _is_client_supplied_content(r.title, r.description):
            continue
        out.append(
            Deliverable(
                id="",
                title=r.title,
                description=_clean(r.description),
                included=True,
                source_requirement_ids=[r.id],
                note="",
            )
        )

    # Deduplicate by title
    seen: set[str] = set()
    unique: list[Deliverable] = []
    for d in out:
        k = d.title.lower().strip()
        if k in seen:
            continue
        seen.add(k)
        unique.append(d)
    for i, d in enumerate(unique, 1):
        d.id = f"D-{i}"
    return unique


# --------------------------------------------------------------------------- client-facing helpers

def _overview(project: ProjectInfo) -> str:
    """One concise overview paragraph — the objective when present, otherwise the summary.

    The objective and summary usually restate each other, so only one is used (never both).
    """
    objective = _clean(project.objective)
    summary = _clean(project.summary)
    text = objective or summary
    if not text:
        return "No objective could be derived from the request."
    # Keep the overview to the first one or two sentences.
    return _first_sentence(text, limit=320)


def _format_budget(budget: BudgetInfo) -> list[str]:
    if not budget.mentioned:
        return ["- **Budget:** Not specified — see Missing decisions."]
    lines: list[str] = []
    if budget.amount_text:
        amount = _clean(budget.amount_text)
    elif budget.amount_min is not None or budget.amount_max is not None:
        lo = f"{budget.amount_min:,.0f}" if budget.amount_min is not None else "?"
        hi = f"{budget.amount_max:,.0f}" if budget.amount_max is not None else "?"
        amount = f"{lo}–{hi}"
    else:
        amount = _clean(budget.source_quote) or "Mentioned"
    # Currency is only shown when the request explicitly states one.
    has_currency_symbol = any(sym in amount for sym in ("₹", "Rs", "rs", "INR", "inr", "$", "USD", "usd", "€", "EUR", "£", "GBP"))
    if budget.currency_verified and budget.currency and not has_currency_symbol:
        prefixes = {"INR": "Rs ", "USD": "$", "EUR": "€", "GBP": "£"}
        prefix = prefixes.get(budget.currency, budget.currency + " ")
        amount = f"{prefix}{amount}"
        has_currency_symbol = True
    line = f"- **Budget:** {amount}"
    if budget.is_flexible and budget.is_flexible_verified:
        line += " (client indicates flexibility)"
    if not budget.currency_verified and not has_currency_symbol:
        line += " — currency not stated"
    lines.append(line)
    if budget.source_quote:
        lines.append(f"  {_quote(budget.source_quote)}")
    return lines


def _format_timeline(timeline: TimelineInfo) -> list[str]:
    if not timeline.mentioned:
        return ["- **Timeline:** Not specified — see Missing decisions."]
    parts: list[str] = []
    if timeline.deadline_text:
        parts.append(_clean(timeline.deadline_text))
    if timeline.deadline_iso and timeline.deadline_iso not in timeline.deadline_text:
        parts.append(f"({timeline.deadline_iso})")
    if timeline.duration_text and timeline.duration_text.lower() not in " ".join(parts).lower():
        # "duration: quickly" reads oddly: a vague urgency word is the timeline itself, not a duration.
        if re.fullmatch(r"(?i)(quickly|soon|asap|as soon as possible|urgent(?:ly)?|immediately|rapidly|at the earliest)", timeline.duration_text.strip()):
            if not parts:
                parts.append(f"needs to be delivered “{_clean(timeline.duration_text).lower()}”")
        else:
            parts.append(f"duration: {_clean(timeline.duration_text)}")
    if not parts:
        parts.append(_clean(timeline.source_quote) or "Mentioned")
    suffix = ""
    if timeline.is_fixed_verified and not timeline.is_event_anchored:
        suffix = " — fixed deadline"
    elif timeline.is_event_anchored:
        suffix = " — exact calendar date to be confirmed"
    elif not timeline.deadline_iso:
        suffix = " — exact date to be confirmed"
    lines = [f"- **Timeline:** {' · '.join(parts)}{suffix}"]
    if timeline.source_quote:
        lines.append(f"  {_quote(timeline.source_quote)}")
    return lines


def _human_source_label(kind: str, label: str) -> str:
    """Readable source name; never exposes internal kind codes or truncated headings."""
    label = _clean(label)
    if kind == "text" and (not label or label.lower() in ("client request", "text")):
        return "Original client request"
    if kind == "clarification_answer":
        return "Client clarification"
    if kind and kind in _SOURCE_KIND_LABEL and (not label or label == kind):
        return _SOURCE_KIND_LABEL[kind]
    return label or _SOURCE_KIND_LABEL.get(kind, "Source")


def _provenance_label(item) -> str:
    """Human-readable source/location provenance for multi-source briefs."""
    ev = (getattr(item, "evidence", None) or [None])[0]
    label = getattr(item, "source_label", "") or (getattr(ev, "source_label", "") if ev is not None else "")
    kind = getattr(item, "source_kind", "") or (getattr(ev, "source_kind", "") if ev is not None else "")
    loc = getattr(ev, "location_label", "") if ev is not None else ""
    if kind == "clarification_answer":
        m = re.search(r"(?i)round\s+(\d+)", label or loc or "")
        return f"Client clarification{(' — Round ' + m.group(1)) if m else ''}"
    if loc and re.search(r"(?i)^client answer\s*[—-]", loc):
        # Older answer sources carried a truncated question in the location label.
        return "Client clarification"
    label = _human_source_label(kind, label)
    loc = _clean(loc)
    if loc and loc.lower() != label.lower() and not re.search(r"(?i)round\s+\d+", loc):
        return f"{label} · {loc}"
    return label or loc


def _requirement_line(r: Requirement, show_provenance: bool = False) -> list[str]:
    desc = _clean(r.description) or _clean(r.title)
    lines = [f"- **{_clean(r.title)}** — {desc}"]
    if show_provenance:
        prov = _provenance_label(r)
        if prov:
            lines.append(f"  - _Source: {prov}_")
    if r.source_quote:
        lines.append(f"  {_quote(r.source_quote)}")
    return lines


def _unclear_line(r: Requirement) -> list[str]:
    """Client-facing line for an unclear item — no internal flags, no AI rationale."""
    title = _clean(r.title)
    desc = _clean(r.description)
    terms = [t for t in (r.ambiguity_terms or []) if t]
    flags = set(r.review_flags)
    if "contradiction" in flags or "negated_statement_as_requirement" in flags:
        detail = "Conflicts with another statement in the request — see Contradictions below. Not in scope until the client confirms."
    elif "event_anchored_deadline" in flags:
        detail = desc or "The deadline refers to an event rather than a calendar date — the exact date is to be confirmed."
    elif "vague_wording" in flags or terms:
        # Synthesized vague-wording entries already carry the vague words in the title.
        detail = "Currently vague — needs a concrete decision before it can be scoped." if title.lower().startswith(("undefined", "unspecified", "approximate", "unquantified", "open-ended")) else (
            f"Relies on vague wording ({', '.join(terms)}) — needs a concrete decision." if terms else desc
        )
    elif r.is_inferred or flags & {"quote_fabricated", "no_evidence", "quote_partial"}:
        detail = "Not stated explicitly in the request — needs confirmation before it becomes agreed scope."
    elif "unsupported_addition" in flags:
        detail = "Details are not supported by the request — needs confirmation."
    elif "numeric_not_in_evidence" in flags:
        detail = "Numbers in this item are not stated in the request — needs confirmation."
    else:
        detail = desc or "Stated, but not specific enough to confirm."
    lines = [f"- **{title}** — {detail}"]
    if r.source_quote:
        lines.append(f"  {_quote(r.source_quote)}")
    return lines


def _question_line(q: ClarificationQuestion, idx: int) -> list[str]:
    return [f"{idx}. **[{_PRIORITY_LABEL.get(q.priority.value, q.priority.value)}]** {_clean(q.question)}"]


def _pref_label(aspect: str) -> str:
    return _clean(aspect).replace("_", " ").title()


# --------------------------------------------------------------------------- brief

def generate_brief(
    *,
    project: ProjectInfo,
    original_request: str,
    confirmed: list[Requirement],
    unclear: list[Requirement],
    missing: list[MissingDecision],
    contradictions: list[Contradiction],
    exclusions: list[Exclusion],
    deliverables: list[Deliverable],
    recommendations: list[Recommendation],
    questions: list[ClarificationQuestion],
    preferences: list[Preference],
    budget: BudgetInfo,
    timeline: TimelineInfo,
    integrations: list[Integration],
    constraints: list[Constraint],
    sources: list | None = None,
    clarification_context: str = "",
) -> str:
    lines: list[str] = []
    add = lines.append
    show_provenance = bool(sources)

    # ---------------------------------------------------------------- Header
    add(f"# {_clean(project.title)}")
    add("")
    add(f"**Project type:** {project.project_type_label}  ")
    add("**Status:** Draft for client confirmation. Items under *Needs clarification* and *Missing decisions* are not agreed scope.")
    add("")

    # ---------------------------------------------------------------- Overview (single paragraph)
    add("## Overview")
    add("")
    add(_overview(project))
    add("")

    # ---------------------------------------------------------------- Budget & timeline
    add("## Budget and timeline")
    add("")
    lines.extend(_format_budget(budget))
    lines.extend(_format_timeline(timeline))
    add("")

    # ---------------------------------------------------------------- Confirmed requirements
    add("## Confirmed requirements")
    add("")
    if confirmed:
        for r in confirmed:
            lines.extend(_requirement_line(r, show_provenance=show_provenance))
        add("")
    else:
        add("_No requirements could be confirmed from the request as written._")
        add("")

    # ---------------------------------------------------------------- Needs clarification
    add("## Needs clarification")
    add("")
    if unclear:
        for r in unclear:
            lines.extend(_unclear_line(r))
        add("")
    else:
        add("_None._")
        add("")

    # ---------------------------------------------------------------- Contradictions
    add("## Contradictions in the request")
    add("")
    if contradictions:
        for c in contradictions:
            add(f"- **{_clean(c.title)}** — {_clean(c.description)}")
            if show_provenance and (getattr(c, "source_a_label", "") or getattr(c, "source_b_label", "")):
                add(f"  - Sources: {getattr(c, 'source_a_label', '') or 'source'} ↔ {getattr(c, 'source_b_label', '') or 'source'}")
            add(f"  - {_quote(c.quote_a)}")
            add(f"  - {_quote(c.quote_b)}")
        add("")
    else:
        add("_None detected._")
        add("")

    # ---------------------------------------------------------------- Exclusions
    add("## Explicit exclusions")
    add("")
    if exclusions:
        for e in exclusions:
            add(f"- **{_clean(e.title)}**{(' — ' + _clean(e.description)) if _clean(e.description) else ''}")
        add("")
    else:
        add("_None stated._")
        add("")

    # ---------------------------------------------------------------- Missing decisions
    add("## Missing decisions")
    add("")
    if missing:
        for m in missing:
            add(f"- **{_clean(m.title)}** ({_PRIORITY_LABEL.get(m.priority.value, m.priority.value)}) — {_clean(m.description)}")
    else:
        add("_None._")
    add("")

    # ---------------------------------------------------------------- Deliverables checklist
    add("## Deliverables checklist")
    add("")
    add("_Only deliverables supported by confirmed requirements are listed._")
    add("")
    if deliverables:
        for d in deliverables:
            add(f"- [ ] {_clean(d.title)}{(' — ' + _clean(d.description)) if _clean(d.description) else ''}")
    else:
        add("_No deliverables can be confirmed yet — resolve the open questions first._")
    add("")

    # ---------------------------------------------------------------- Preferences, integrations, constraints
    confirmed_prefs = [p for p in preferences if not p.vague]
    vague_prefs = [p for p in preferences if p.vague]
    if confirmed_prefs or integrations or constraints:
        add("## Preferences and constraints")
        add("")
        for p in confirmed_prefs:
            add(f"- **{_pref_label(p.aspect)}:** {_clean(p.value)} — {_inline_quote(p.source_quote)}")
        for p in vague_prefs:
            add(f"- **{_pref_label(p.aspect)} (to be clarified):** {_clean(p.value)} — {_inline_quote(p.source_quote)}")
        for i in integrations:
            purpose = _clean(i.purpose)
            line = f"- **Integration — {_clean(i.name)}**"
            if purpose and purpose.lower() not in _clean(i.source_quote).lower():
                line += f" — {purpose}"
            add(f"{line} — {_inline_quote(i.source_quote)}")
        for c in constraints:
            add(f"- **Constraint — {_clean(c.title)}**{(' — ' + _clean(c.description)) if _clean(c.description) else ''}")
        add("")

    # ---------------------------------------------------------------- Questions
    add("## Clarification questions")
    add("")
    if questions:
        for idx, q in enumerate(questions, 1):
            lines.extend(_question_line(q, idx))
    else:
        add("_No blocking questions._")
    add("")

    # ---------------------------------------------------------------- Recommendations (optional only)
    if recommendations:
        add("## Optional recommendations (not included in scope)")
        add("")
        add("_Suggestions only. These are NOT part of the confirmed scope unless the client explicitly approves them._")
        add("")
        for rec in recommendations:
            add(f"- **{_clean(rec.title)}** — {_clean(rec.description)} _{_clean(rec.rationale)}_")
        add("")

    # ---------------------------------------------------------------- Clarification answers
    if clarification_context:
        add("## Clarification answers incorporated")
        add("")
        add(clarification_context.strip())
        add("")

    # ---------------------------------------------------------------- Sources
    if sources:
        add("## Sources")
        add("")
        for src in sources:
            kind = getattr(src, "kind", "")
            label = _clean(getattr(src, "label", "") or "")
            meta = getattr(src, "meta", {}) or {}
            if kind == "clarification_answer":
                round_no = meta.get("round_number")
                heading = f"Client clarification{f' — Round {round_no}' if round_no else ''}"
                add(f"### {heading}")
                add("")
                question = _clean(str(meta.get("question", "") or ""))
                if question:
                    # The full question is shown; long headings wrap instead of truncating.
                    add(f"**Question:** {question}")
                    add("")
                body = (getattr(src, "original_text", "") or "").strip()
                for line in body.splitlines() or [""]:
                    add(f"> {line}" if line.strip() else ">")
                add("")
                status = meta.get("historical_resolution_status", "")
                if status == "needs_further_clarification":
                    summary = _clean(str(meta.get("historical_resolution_summary", "") or ""))
                    add("_Status: Follow-up required — this answer did not fully resolve the question._" + (f" {summary}" if summary else ""))
                    add("")
                continue
            if kind == "text":
                original_label = "Original client request" if label.lower() in ("client request", "original client request", "text") else label
                add(f"### {original_label}")
                add("")
            else:
                kind_label = _SOURCE_KIND_LABEL.get(kind, "Uploaded document")
                add(f"### {kind_label}: {label}" if label else f"### {kind_label}")
                add("")
            body = (getattr(src, "original_text", "") or "").strip()
            if len(body) > 8000:
                body = body[:8000].rstrip() + "\n…[truncated — see the analysis workspace for the full text]"
            for line in body.splitlines() or [""]:
                add(f"> {line}" if line.strip() else ">")
            add("")
    else:
        # ---------------------------------------------------------------- Original request
        add("## Original client request")
        add("")
        for line in original_request.strip().splitlines() or [""]:
            add(f"> {line}" if line.strip() else ">")
        add("")
    add("---")
    add("_Generated by BriefReady AI. Quoted evidence is verified against the original request; see the analysis workspace for detailed validation notes._")

    return "\n".join(lines).rstrip() + "\n"
