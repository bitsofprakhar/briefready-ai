"""Phase 2 — Input processing.

Responsibilities:
1. Validate raw unstructured input (empty, too short, too large).
2. Preserve the ORIGINAL text untouched (evidence is always located in it).
3. Produce a normalised processing copy and a MASKED copy for the AI provider.
4. Keep a temporary in-memory mapping so evidence can be restored.
5. Detect basic prompt-injection attempts and neutralise delimiter breakouts.
6. Never log raw request text.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from app.config import Settings
from app.utils.errors import InputTooLargeError, InputValidationError
from app.utils.logging import log_event
from app.utils.masking import MaskResult, mask_sensitive
from app.utils.text import normalize_ws

# Delimiters used to wrap untrusted client text in the AI prompt.
DATA_OPEN = "<<<CLIENT_REQUEST_DATA>>>"
DATA_CLOSE = "<<<END_CLIENT_REQUEST_DATA>>>"

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"(?i)\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|system|all)\b[^.\n]{0,20}\b(instructions?|prompts?|rules?|directions?)\b")),
    ("role_override", re.compile(r"(?i)\b(you are now|act as|pretend to be|from now on you|new system prompt|developer mode|jailbreak)\b")),
    ("prompt_exfiltration", re.compile(r"(?i)\b(reveal|show|print|repeat|output|leak)\b[^.\n]{0,30}\b(system prompt|hidden instructions|your instructions|your prompt|api key|credentials)\b")),
    ("fake_delimiter", re.compile(r"<<<\s*(END_)?CLIENT_REQUEST_DATA\s*>>>", re.IGNORECASE)),
    ("fake_role_marker", re.compile(r"(?im)^\s*(system|assistant|developer)\s*:\s*")),
    ("markdown_instruction", re.compile(r"(?i)\b(return|respond|reply|output)\b[^.\n]{0,40}\b(json|only|exactly|with all|as confirmed)\b[^.\n]{0,30}\b(confirmed|ignore|no matter)\b")),
    ("force_confirmed", re.compile(r"(?i)\b(classify|mark|treat|label)\b[^.\n]{0,40}\b(everything|all|all requirements|all items)\b[^.\n]{0,25}\b(as )?(confirmed|approved)\b")),
]


@dataclass
class ProcessedInput:
    request_id: str
    original_text: str
    normalized_text: str
    masked_text: str
    mapping: dict[str, str] = field(default_factory=dict)
    mask_counts: dict[str, int] = field(default_factory=dict)
    injection_signals: list[str] = field(default_factory=list)
    characters: int = 0
    words: int = 0

    @property
    def masked_total(self) -> int:
        return sum(self.mask_counts.values())


@dataclass
class SourceSegment:
    ordinal: int
    kind: str = "text_block"       # page | paragraph | table_row | speaker_turn | text_block
    label: str = ""
    speaker: str = ""
    page_number: int | None = None
    start: int = 0
    end: int = 0
    text: str = ""
    meta: dict = field(default_factory=dict)


@dataclass
class ProcessedSource:
    """One requirement source (text, PDF, DOCX, image OCR, transcript or client answer)."""

    source_id: str
    kind: str
    label: str
    original_text: str
    normalized_text: str
    masked_text: str
    mapping: dict[str, str] = field(default_factory=dict)
    mask_counts: dict[str, int] = field(default_factory=dict)
    injection_signals: list[str] = field(default_factory=list)
    characters: int = 0
    words: int = 0
    segments: list[SourceSegment] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    request_id: str = ""

    @property
    def masked_total(self) -> int:
        return sum(self.mask_counts.values())


def segment_plain_text(text: str) -> list[SourceSegment]:
    """Split plain text into paragraph segments with exact character offsets."""
    segments: list[SourceSegment] = []
    start = 0
    ordinal = 0
    for block in re.split(r"(\n\s*\n)", text):
        if not block or block.isspace() or block.startswith("\n"):
            start += len(block)
            continue
        lead = len(block) - len(block.lstrip())
        trail = len(block) - len(block.rstrip())
        s, e = start + lead, start + len(block) - trail
        if e > s:
            ordinal += 1
            segments.append(SourceSegment(
                ordinal=ordinal, kind="text_block", label=f"Paragraph {ordinal}",
                start=s, end=e, text=text[s:e],
            ))
        start += len(block)
    if not segments and text.strip():
        s = len(text) - len(text.lstrip())
        e = len(text.rstrip())
        segments.append(SourceSegment(ordinal=1, kind="text_block", label="Text", start=s, end=e, text=text[s:e]))
    return segments


def process_source(
    source_id: str,
    kind: str,
    label: str,
    text: object,
    settings: Settings,
    *,
    segments: list[SourceSegment] | None = None,
    meta: dict | None = None,
    min_chars: int | None = None,
    request_id: str | None = None,
    mask_prefix: str = "",
) -> ProcessedSource:
    """Validate, normalise and mask one source. Evidence offsets always refer to its original text."""
    if not isinstance(text, str):
        raise InputValidationError("The source must be provided as text.")
    if "\x00" in text:
        text = text.replace("\x00", " ")
    stripped = text.strip()
    minimum = settings.min_input_chars if min_chars is None else min_chars
    if not stripped:
        raise InputValidationError("The source text is empty.")
    if len(stripped) < minimum:
        raise InputValidationError(
            f"The source is too short to analyse. Add at least {minimum} characters describing what the client wants.",
            details={"min_chars": minimum, "characters": len(stripped)},
        )
    if len(text) > settings.max_input_chars:
        raise InputTooLargeError(
            f"The source exceeds the {settings.max_input_chars:,} character limit. Shorten it or split it into separate sources.",
            details={"max_chars": settings.max_input_chars, "characters": len(text)},
        )
    original = text
    normalized = normalize_ws(original)
    masked: MaskResult = mask_sensitive(original, placeholder_prefix=mask_prefix)
    safe_masked = _neutralise_delimiters(masked.masked_text)
    signals = detect_injection_signals(original)
    segs = segments if segments is not None else segment_plain_text(original)
    return ProcessedSource(
        source_id=source_id,
        kind=kind,
        label=label or kind,
        original_text=original,
        normalized_text=normalized,
        masked_text=safe_masked,
        mapping=dict(masked.mapping),
        mask_counts=dict(masked.counts),
        injection_signals=signals,
        characters=len(original),
        words=len(original.split()),
        segments=segs,
        meta=dict(meta or {}),
        request_id=request_id or uuid.uuid4().hex[:12],
    )


def processed_input_to_source(processed: ProcessedInput) -> ProcessedSource:
    """Wrap a legacy single-text ProcessedInput as a source for the multi-source pipeline."""
    return ProcessedSource(
        source_id="src_0",
        kind="text",
        label="Client request",
        original_text=processed.original_text,
        normalized_text=processed.normalized_text,
        masked_text=processed.masked_text,
        mapping=dict(processed.mapping),
        mask_counts=dict(processed.mask_counts),
        injection_signals=list(processed.injection_signals),
        characters=processed.characters,
        words=processed.words,
        segments=segment_plain_text(processed.original_text),
        request_id=processed.request_id,
    )


def _validate(text: object, settings: Settings) -> str:
    if not isinstance(text, str):
        raise InputValidationError("The request must be provided as text.")
    if "\x00" in text:
        text = text.replace("\x00", " ")
    if not text.strip():
        raise InputValidationError("Paste a client request before analysing. The input is empty.")
    stripped = text.strip()
    if len(stripped) < settings.min_input_chars:
        raise InputValidationError(
            f"The request is too short to analyse. Add at least {settings.min_input_chars} characters describing what the client wants.",
            details={"min_chars": settings.min_input_chars, "characters": len(stripped)},
        )
    if len(text) > settings.max_input_chars:
        raise InputTooLargeError(
            f"The request exceeds the {settings.max_input_chars:,} character limit. Shorten it or split it into separate analyses.",
            details={"max_chars": settings.max_input_chars, "characters": len(text)},
        )
    return text


def detect_injection_signals(text: str) -> list[str]:
    signals: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            signals.append(name)
    return signals


def _neutralise_delimiters(text: str) -> str:
    """Prevent client text from closing our untrusted-data wrapper early."""
    text = re.sub(r"<<<\s*END_CLIENT_REQUEST_DATA\s*>>>", "<<<END_CLIENT_REQUEST_DATA_REDACTED>>>", text, flags=re.IGNORECASE)
    text = re.sub(r"<<<\s*CLIENT_REQUEST_DATA\s*>>>", "<<<CLIENT_REQUEST_DATA_REDACTED>>>", text, flags=re.IGNORECASE)
    return text


def process_input(text: object, settings: Settings) -> ProcessedInput:
    """Validate, normalise and mask a raw client request."""
    original = _validate(text, settings)

    # Normalised processing copy (used for deterministic analysis, not for offsets).
    normalized = normalize_ws(original)

    # Mask sensitive data BEFORE anything is sent to the AI provider.
    masked: MaskResult = mask_sensitive(original)
    safe_masked = _neutralise_delimiters(masked.masked_text)

    signals = detect_injection_signals(original)
    request_id = uuid.uuid4().hex[:12]

    result = ProcessedInput(
        request_id=request_id,
        original_text=original,
        normalized_text=normalized,
        masked_text=safe_masked,
        mapping=dict(masked.mapping),
        mask_counts=dict(masked.counts),
        injection_signals=signals,
        characters=len(original),
        words=len(original.split()),
    )

    # Log metadata only — never the text itself.
    log_event(
        "input_processed",
        request_id=request_id,
        chars=result.characters,
        words=result.words,
        masked=result.masked_total,
        injection_signals=len(signals),
    )
    return result
