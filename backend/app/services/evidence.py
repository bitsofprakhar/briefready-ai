"""Evidence location utilities: find exact quotes in the ORIGINAL request text.

The model receives a masked copy. When it returns a quote containing placeholders
like [EMAIL_1], we restore them before searching the original text. We never move
or "snap" a quote to a different location than where the exact text occurs.
"""
from __future__ import annotations

import re

from app.schemas.analysis import EvidenceSpan, QuoteStatus
from app.utils.masking import restore_placeholders
from app.utils.text import normalize_for_match, normalize_ws

_MIN_PARTIAL_WORDS = 4
_MIN_PARTIAL_RATIO = 0.6


def _clean_quote(quote: str) -> str:
    q = quote.strip()
    # Strip surrounding quotes the model sometimes adds
    if len(q) >= 2 and q[0] in "\"'“”‘’" and q[-1] in "\"'“”‘’":
        q = q[1:-1].strip()
    # Remove common markdown emphasis wrappers
    if len(q) >= 4 and q.startswith("**") and q.endswith("**"):
        q = q[2:-2].strip()
    return q


def _find_all(haystack: str, needle: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    if not needle:
        return spans
    start = 0
    while True:
        idx = haystack.find(needle, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(needle)))
        start = idx + 1
    return spans


def _normalized_index_map(original: str) -> tuple[str, list[int]]:
    """Build a whitespace/case-normalised string plus a map from each normalised char
    index back to the ORIGINAL character index."""
    chars: list[str] = []
    index_map: list[int] = []
    prev_space = True
    for i, ch in enumerate(original):
        c = ch
        if c in "’‘":
            c = "'"
        elif c in "“”":
            c = '"'
        elif c in "–—":
            c = "-"
        elif c == " ":
            c = " "
        low = c.lower()
        if low.isspace():
            if prev_space:
                continue
            chars.append(" ")
            index_map.append(i)
            prev_space = True
        else:
            chars.append(low)
            index_map.append(i)
            prev_space = False
    # trim trailing space
    while chars and chars[-1] == " ":
        chars.pop()
        index_map.pop()
    return "".join(chars), index_map


def locate_quote(quote: str, original: str, mapping: dict[str, str] | None = None) -> tuple[QuoteStatus, list[EvidenceSpan]]:
    """Locate an exact (or whitespace-normalised) quote in the original request."""
    raw = _clean_quote(quote or "")
    if not raw:
        return QuoteStatus.ABSENT, []

    restored = restore_placeholders(raw, mapping or {})
    candidates = [restored]
    if restored != raw:
        candidates.append(raw)

    for cand in candidates:
        # 1. Exact substring match
        spans = _find_all(original, cand)
        if spans:
            return QuoteStatus.VERIFIED, [EvidenceSpan(start=s, end=e, text=original[s:e]) for s, e in spans]

    # 2. Whitespace / case / punctuation style normalised match
    norm_orig, idx_map = _normalized_index_map(original)
    for cand in candidates:
        norm_q = normalize_for_match(cand)
        if len(norm_q) < 3:
            continue
        idx = norm_orig.find(norm_q)
        if idx != -1:
            start = idx_map[idx]
            end = idx_map[idx + len(norm_q) - 1] + 1
            return QuoteStatus.NORMALIZED, [EvidenceSpan(start=start, end=end, text=original[start:end])]

    # 3. Partial: the longest sentence fragment of the quote that exists verbatim
    for cand in candidates:
        best = _best_partial(cand, original)
        if best is not None:
            return QuoteStatus.PARTIAL, [best]

    return QuoteStatus.FABRICATED, []


def _best_partial(quote: str, original: str) -> EvidenceSpan | None:
    # Try progressively smaller word windows from the quote.
    words = [w for w in re.split(r"\s+", quote.strip()) if w]
    if len(words) < _MIN_PARTIAL_WORDS:
        return None
    norm_orig, idx_map = _normalized_index_map(original)
    best_span: EvidenceSpan | None = None
    best_len = 0
    n = len(words)
    # sliding windows, longest first
    for size in range(n, _MIN_PARTIAL_WORDS - 1, -1):
        for start_w in range(0, n - size + 1):
            fragment = " ".join(words[start_w:start_w + size])
            norm_frag = normalize_for_match(fragment)
            if len(norm_frag) < 12:
                continue
            idx = norm_orig.find(norm_frag)
            if idx != -1:
                s = idx_map[idx]
                e = idx_map[idx + len(norm_frag) - 1] + 1
                if size > best_len:
                    best_len = size
                    best_span = EvidenceSpan(start=s, end=e, text=original[s:e])
                break
        if best_span is not None and best_len / n >= _MIN_PARTIAL_RATIO:
            break
    if best_span is None:
        return None
    # Only accept partial matches that cover most of the claimed quote.
    if best_len / n < _MIN_PARTIAL_RATIO:
        return None
    return best_span


def quote_in_text(quote: str, text: str, mapping: dict[str, str] | None = None) -> bool:
    status, _ = locate_quote(quote, text, mapping)
    return status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED)


def annotate_span(span: EvidenceSpan, source) -> EvidenceSpan:
    """Attach source/location provenance to a span located in a ProcessedSource."""
    segment = None
    for seg in getattr(source, "segments", []) or []:
        if seg.start <= span.start < seg.end or (seg.start == span.start and seg.end == span.end):
            segment = seg
            break
    if segment is None:
        for seg in getattr(source, "segments", []) or []:
            if span.start < seg.end and span.end > seg.start:
                segment = seg
                break
    image_ref = str((getattr(source, "meta", {}) or {}).get("image_ref", "")) if getattr(source, "kind", "") == "image" else ""
    return span.model_copy(update={
        "source_id": getattr(source, "source_id", ""),
        "source_label": getattr(source, "label", ""),
        "source_kind": getattr(source, "kind", ""),
        "location_label": segment.label if segment is not None else getattr(source, "label", ""),
        "page_number": segment.page_number if segment is not None else None,
        "speaker": segment.speaker if segment is not None else "",
        "image_ref": image_ref,
    })


def locate_quote_in_sources(
    quote: str,
    sources: list,
    preferred_source_id: str = "",
) -> tuple[QuoteStatus, list[EvidenceSpan], object | None]:
    """Locate a quote in a named source, falling back to a unique match across all sources.

    Returns (status, annotated spans, source). A quote that matches several different
    sources ambiguously is treated as fabricated unless a preferred source resolves it.
    """
    raw = _clean_quote(quote or "")
    if not raw:
        return QuoteStatus.ABSENT, [], None
    if not sources:
        return QuoteStatus.FABRICATED, [], None

    preferred = next((s for s in sources if s.source_id == preferred_source_id), None)
    if preferred is not None:
        status, spans = locate_quote(raw, preferred.original_text, preferred.mapping)
        if status != QuoteStatus.FABRICATED:
            return status, [annotate_span(sp, preferred) for sp in spans], preferred

    matches: list[tuple[QuoteStatus, list[EvidenceSpan], object]] = []
    for src in sources:
        if preferred is not None and src.source_id == preferred.source_id:
            continue
        status, spans = locate_quote(raw, src.original_text, src.mapping)
        if status != QuoteStatus.FABRICATED:
            matches.append((status, [annotate_span(sp, src) for sp in spans], src))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        # Prefer an exact match if exactly one source has it; otherwise ambiguous.
        exact = [m for m in matches if m[0] in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED)]
        if len(exact) == 1:
            return exact[0]
        return QuoteStatus.FABRICATED, [], None
    return QuoteStatus.FABRICATED, [], None


def normalize_quote_for_compare(q: str) -> str:
    return normalize_ws(q).lower()


def restore_extraction_text(extraction, mapping: dict[str, str]):
    """Restore masked placeholders (e.g. [EMAIL_1]) in AI-authored text fields.

    The model only ever sees masked text, so any placeholder it echoes back in a title,
    description, question or note is replaced with the original value before validation
    and display. Source quotes are restored too — locate_quote then finds them verbatim.
    """
    if not mapping:
        return extraction

    from app.utils.masking import restore_placeholders

    def fix(s: str) -> str:
        return restore_placeholders(s or "", mapping)

    def fix_list(items: list[str]) -> list[str]:
        return [fix(x) for x in items]

    for r in extraction.requirements:
        r.title = fix(r.title)
        r.description = fix(r.description)
        r.source_quote = fix(r.source_quote)
        r.rationale = fix(r.rationale)
        r.constraints = fix_list(r.constraints)
    for d in extraction.deliverables:
        d.title = fix(d.title)
        d.description = fix(d.description)
        d.source_quote = fix(d.source_quote)
    for p in extraction.design_preferences:
        p.value = fix(p.value)
        p.source_quote = fix(p.source_quote)
    for attr in ("amount_text", "notes", "source_quote"):
        setattr(extraction.budget, attr, fix(getattr(extraction.budget, attr)))
    for attr in ("deadline_text", "duration_text", "notes", "source_quote"):
        setattr(extraction.timeline, attr, fix(getattr(extraction.timeline, attr)))
    for c in extraction.constraints:
        c.title = fix(c.title)
        c.description = fix(c.description)
        c.source_quote = fix(c.source_quote)
    for i in extraction.integrations:
        i.name = fix(i.name)
        i.purpose = fix(i.purpose)
        i.source_quote = fix(i.source_quote)
    for e in extraction.exclusions:
        e.title = fix(e.title)
        e.description = fix(e.description)
        e.source_quote = fix(e.source_quote)
    for a in extraction.ambiguities:
        a.quote = fix(a.quote)
        a.term = fix(a.term)
        a.why = fix(a.why)
    for c in extraction.contradictions:
        c.quote_a = fix(c.quote_a)
        c.quote_b = fix(c.quote_b)
        c.explanation = fix(c.explanation)
    for q in extraction.open_questions:
        q.question = fix(q.question)
        q.why = fix(q.why)
        q.related_to = fix(q.related_to)
    return extraction
