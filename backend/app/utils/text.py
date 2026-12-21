"""Text helpers shared by validation and intelligence engines."""
from __future__ import annotations

import re

_WS_RE = re.compile(r"\s+")

STOPWORDS = frozenset(
    """
    a an the and or but if then else of to in on at by for with from as is are was were be been being
    this that these those it its it's they them their we our us you your i me my he she his her
    will would shall should can could may might must do does did done have has had having not no nor
    so than too very just also into over under about above below between through during before after
    there here when where which who whom what why how all any both each few more most other some such
    only own same up down out off again further once page pages site website app application want wants
    wanted need needs needed like would love please client customer customers user users thing things
    get got make made use used using via per etc one two three new
    display displays show shows provide provides provided providing ensure ensures secure securely
    handle handles handling handled allow allows allowing enable enables enabling support supports supporting
    include includes including offer offers offering capability capabilities functionality feature features
    option options information dedicated suitable appropriate proper properly every general typically
    """.split()
)

_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9'\-]*")


def normalize_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def normalize_for_match(text: str) -> str:
    """Lowercase + unify quotes/dashes + collapse whitespace (keeps character count stable per token)."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-").replace(" ", " ")
    return normalize_ws(text).lower()


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def content_tokens(text: str) -> list[str]:
    """Significant words (length >= 4, not stopwords), lightly stemmed by trimming plural 's'."""
    out: list[str] = []
    for tok in tokenize(text):
        tok = tok.strip("'-")
        if len(tok) < 4 or tok in STOPWORDS:
            continue
        if tok.endswith("'s"):
            tok = tok[:-2]
        if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        if tok and tok not in STOPWORDS:
            out.append(tok)
    return out


_ABBREVIATIONS = {"e.g", "i.e", "etc", "rs", "mr", "mrs", "ms", "dr", "vs", "no", "fig", "approx", "inc", "ltd", "co", "st", "rd", "ave", "pvt"}


def split_sentences(text: str) -> list[tuple[int, int, str]]:
    """Split into sentence spans (start, end, sentence) against the ORIGINAL text.

    Handles newlines and common terminators while keeping exact offsets.
    A period does not end a sentence when it is inside a number (3.5), a domain
    (kinfolk.com) or a common abbreviation (e.g., Rs.).
    """
    spans: list[tuple[int, int, str]] = []
    n = len(text)
    start = 0
    i = 0
    while i < n:
        ch = text[i]
        if ch in ".!?\n;":
            if ch == ".":
                # Not a terminator when the next character is not whitespace (decimals, domains)
                if i + 1 < n and not text[i + 1].isspace():
                    i += 1
                    continue
                # Not a terminator after a known abbreviation ("e.g.", "Rs.")
                k = i - 1
                while k >= 0 and (text[k].isalpha() or text[k] == "."):
                    k -= 1
                prev_word = text[k + 1:i].lower()
                if prev_word in _ABBREVIATIONS:
                    i += 1
                    continue
            end = i + 1
            seg = text[start:end]
            if seg.strip():
                spans.append((start, end, seg))
            start = end
        i += 1
    if start < n and text[start:].strip():
        spans.append((start, n, text[start:]))
    return spans


def excerpt(text: str, start: int, end: int, pad: int = 40) -> str:
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    return text[a:b]
