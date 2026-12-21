"""Safe, minimal logging helpers.

Client request text, masked mappings and credentials must never be written to logs.
Only structured metadata (stage names, durations, error codes) is logged.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

logger = logging.getLogger("briefready")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def log_event(event: str, **fields: object) -> None:
    """Log a structured event. Callers must only pass non-sensitive metadata."""
    safe = " ".join(f"{k}={v!r}" for k, v in fields.items())
    logger.info("event=%s %s", event, safe)


@contextmanager
def timed_stage(stage: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        log_event("stage_complete", stage=stage, ms=round((time.perf_counter() - start) * 1000, 1))
