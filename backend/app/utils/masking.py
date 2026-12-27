"""Sensitive-information masking before any text is sent to the AI provider.

Design:
- The ORIGINAL client text is never modified and never sent to the model.
- A MASKED copy is produced where emails, phone numbers, credential-like tokens and
  long card-like numbers are replaced with stable placeholders such as [EMAIL_1].
- A temporary mapping placeholder -> original value lives only in memory for the
  duration of one request and is used to restore source evidence after extraction.

Honest limitation: regex masking is best-effort. It cannot detect every kind of
personal or confidential information (for example names, addresses written in prose,
or secrets that do not match a known pattern).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Order matters: credentials first (so tokens inside URLs/emails are caught whole).
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("CREDENTIAL", re.compile(
        r"(?i)\b(?:api[\s_-]?key|apikey|secret[\s_-]?key|access[\s_-]?token|auth[\s_-]?token|"
        r"client[\s_-]?secret|password|passwd|pwd|token|bearer)\b\s*(?:is|=|:|->)?\s*"
        r"['\"]?([A-Za-z0-9_\-./+=]{6,})['\"]?"
    )),
    ("APIKEY", re.compile(
        r"\b(?:sk-[A-Za-z0-9_\-]{16,}|(?:sk|rk)_(?:test|live)_[A-Za-z0-9]{16,}|"
        r"AIza[0-9A-Za-z_\-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|"
        r"AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9\-]{10,}|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,})\b"
    )),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("URL", re.compile(r"\bhttps?://[^\s<>\"']+")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("PHONE", re.compile(
        r"(?<![\w+])(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){1,3}\d{3,5}(?![\w])"
    )),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("UPI", re.compile(r"\b[a-zA-Z0-9.\-_]{2,}@(?:upi|okaxis|okhdfcbank|okicici|oksbi|ybl|paytm|apl)\b")),
]

_PLACEHOLDER_RE = re.compile(r"\[(?:[A-Z0-9]+_)?(EMAIL|PHONE|CREDENTIAL|APIKEY|CARD|URL|IFSC|UPI)_(\d+)\]")


@dataclass
class MaskResult:
    masked_text: str
    mapping: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total_masked(self) -> int:
        return sum(self.counts.values())


def _is_plausible_phone(raw: str) -> bool:
    digits = re.sub(r"\D", "", raw)
    if not (10 <= len(digits) <= 15):
        return False
    # Avoid matching plain years / small integer ranges such as "2024 2025"
    return True


def mask_sensitive(text: str, placeholder_prefix: str = "") -> MaskResult:
    """Replace sensitive spans with placeholders. Returns masked text + reversible mapping.

    `placeholder_prefix` (e.g. "S2_") keeps placeholders unique when several sources are
    masked independently and later sent to the model together.
    """
    mapping: dict[str, str] = {}
    counts: dict[str, int] = {}
    counters: dict[str, int] = {}
    occupied: list[tuple[int, int]] = []
    replacements: list[tuple[int, int, str]] = []

    def overlaps(a: int, b: int) -> bool:
        return any(not (b <= s or a >= e) for s, e in occupied)

    for kind, pattern in _PATTERNS:
        for m in pattern.finditer(text):
            # For CREDENTIAL keep the keyword but mask the value (group 1)
            if kind == "CREDENTIAL":
                if m.start(1) < 0:
                    continue
                s, e = m.start(1), m.end(1)
                raw = m.group(1)
                # Do not mask ordinary words after "token" e.g. "token based login"
                if not re.search(r"[0-9]", raw) and len(raw) < 8:
                    continue
                if raw.lower() in {"required", "needed", "based", "login", "system", "please", "below"}:
                    continue
            else:
                s, e = m.start(), m.end()
                raw = m.group(0)
                if kind == "PHONE" and not _is_plausible_phone(raw):
                    continue
                if kind == "CARD" and not (13 <= len(re.sub(r"\D", "", raw)) <= 19):
                    continue
            if overlaps(s, e):
                continue
            counters[kind] = counters.get(kind, 0) + 1
            placeholder = f"[{placeholder_prefix}{kind}_{counters[kind]}]"
            mapping[placeholder] = raw
            counts[kind] = counts.get(kind, 0) + 1
            occupied.append((s, e))
            replacements.append((s, e, placeholder))

    replacements.sort(key=lambda r: r[0])
    out: list[str] = []
    cursor = 0
    for s, e, placeholder in replacements:
        out.append(text[cursor:s])
        out.append(placeholder)
        cursor = e
    out.append(text[cursor:])
    return MaskResult(masked_text="".join(out), mapping=mapping, counts=counts)


def restore_placeholders(text: str, mapping: dict[str, str]) -> str:
    """Replace placeholders in model output with the original values (evidence restoration)."""
    if not mapping:
        return text

    def _sub(m: re.Match[str]) -> str:
        token = m.group(0)
        return mapping.get(token, token)

    return _PLACEHOLDER_RE.sub(_sub, text)


def strip_placeholders(text: str) -> str:
    """Remove placeholder tokens (used when comparing masked text for quote location)."""
    return _PLACEHOLDER_RE.sub("", text)


def find_placeholder_spans(masked_text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _PLACEHOLDER_RE.finditer(masked_text)]
