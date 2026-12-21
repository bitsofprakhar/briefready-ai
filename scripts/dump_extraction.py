"""Dev-only: dump the RAW Gemini ExtractionResult and the validated requirements for one request.

Usage (from backend/):  .venv/Scripts/python ../scripts/dump_extraction.py <case-name> [request-text]
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR.parent / "scripts"))

from app.config import get_settings  # noqa: E402
from app.services.ai_extractor import AIExtractor  # noqa: E402
from app.services.input_processor import process_input  # noqa: E402
from app.services.validation_engine import validate_extraction  # noqa: E402
from eval_real import REQUESTS  # noqa: E402


async def main() -> None:
    name = sys.argv[1]
    if len(sys.argv) > 2:
        text = sys.argv[2]
    else:
        text = dict(REQUESTS)[name]
    settings = get_settings()
    processed = process_input(text, settings)
    extraction, _meta = await AIExtractor(settings).extract(processed)
    print("----- RAW (compact) -----")
    for r in extraction.requirements:
        print(json.dumps(r.model_dump(), ensure_ascii=False))
    print("budget:", extraction.budget.model_dump())
    print("timeline:", extraction.timeline.model_dump())
    print("deliverables:", [d.title for d in extraction.deliverables])
    print("exclusions:", [e.model_dump() for e in extraction.exclusions])
    print("----- VALIDATED -----")
    v = validate_extraction(processed, extraction)
    for r in v.confirmed:
        print("CONFIRMED", r.id, r.title, "| quote:", repr(r.source_quote), "| status:", r.quote_status.value)
    for r in v.unclear:
        print("UNCLEAR  ", r.id, r.title, "| flags:", r.review_flags, "| proposed:", r.proposed_classification, "| quote:", repr(r.source_quote)[:80], "| reasons:", r.classification_reasons[:4])


if __name__ == "__main__":
    asyncio.run(main())
