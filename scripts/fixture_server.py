"""DEV-ONLY helper: run the real FastAPI app with a CONTROLLED extraction fixture.

Purpose: visual UI verification and documentation screenshots when no Gemini API key
is available. This is NOT used in production and does not call any AI service.

Usage:
    cd backend && .venv/Scripts/python -m uvicorn scripts.fixture_server:app --port 8000
(or run this file from the backend directory: python ../scripts/fixture_server.py)
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas.extraction import (  # noqa: E402
    ExtractionResult,
    RawAmbiguity,
    RawBudget,
    RawContradiction,
    RawDeliverable,
    RawExclusion,
    RawIntegration,
    RawProject,
    RawRequirement,
    RawTimeline,
)
from app.services.ai_extractor import AIExtractor  # noqa: E402


def _r(id, title, desc, quote, category="functional", proposed="confirmed"):
    return RawRequirement(id=id, title=title, description=desc, category=category, proposed_classification=proposed, source_quote=quote, constraints=[], rationale="Stated in the request.")


FIXTURE = ExtractionResult(
    project=RawProject(
        title="Pune Bakery Website",
        project_type="business_website",
        project_type_reason="A local bakery wants a website with menu and contact form.",
        objective="Create a website for a Pune bakery that shows the menu, cake photos and a contact form.",
        objective_quote="I need a modern website for it",
        summary="A Pune bakery needs a modern, premium-looking website with its menu, cake photos, a contact form and online payments.",
    ),
    requirements=[
        _r("R1", "Menu page", "Show the bakery menu on the website", "We want our menu"),
        _r("R2", "Cake photos", "Display photos of cakes on the site", "photos of cakes"),
        _r("R3", "Contact form", "Visitors can send enquiries through a contact form", "a contact form on it"),
        _r("R4", "Modern design", "Create a modern looking website", "a modern website", "design"),
        _r("R5", "Premium look", "The site should look premium", "look premium", "design"),
        _r("R6", "User-friendly experience", "Make the website easy for customers to use", "be user-friendly", "non_functional"),
        _r("R7", "Online payments", "Accept online payments on the website", "I want online payments also"),
        _r("R8", "Loyalty points program", "Add a loyalty points program for repeat customers", "We also want a loyalty points program for regular customers"),
        _r("R9", "SEO setup", "Set up basic on-page SEO", "", proposed="assumption", category="seo_marketing"),
    ],
    deliverables=[
        RawDeliverable(title="Responsive bakery website", description="Public marketing site for the bakery", source_quote="I need a modern website for it"),
        RawDeliverable(title="Online menu", description="Menu section listing bakery items", source_quote="We want our menu"),
        RawDeliverable(title="Contact form", description="Enquiry form for customers", source_quote="a contact form on it"),
        RawDeliverable(title="Loyalty program dashboard", description="Customer loyalty management", source_quote="loyalty points program for regular customers"),
    ],
    design_preferences=[],
    budget=RawBudget(mentioned=True, amount_text="around 50k", amount_min=50000, amount_max=50000, currency="INR", is_flexible=False, notes="", source_quote="My budget is around 50k"),
    timeline=RawTimeline(mentioned=True, deadline_text="quickly", deadline_iso="", duration_text="", is_fixed=False, notes="", source_quote="we need it quickly"),
    constraints=[],
    integrations=[],
    exclusions=[],
    ambiguities=[
        RawAmbiguity(quote="It should look premium", term="premium", why="Premium is subjective and needs a visual reference."),
    ],
    contradictions=[
        RawContradiction(
            quote_a="I want online payments also",
            quote_b="customers should not be able to pay through the website",
            explanation="The request asks for online payments but also says customers should not pay through the website.",
        )
    ],
    open_questions=[],
)


class FixtureExtractor(AIExtractor):
    def is_configured(self) -> bool:
        return True

    async def extract(self, processed):  # type: ignore[override]
        return FIXTURE, {"model": "controlled-fixture (no AI call)", "attempts": 1, "duration_ms": 1.0, "repaired_json": False}


settings = Settings(GEMINI_API_KEY="fixture-mode", MAX_INPUT_CHARS=12000, MIN_INPUT_CHARS=20, RATE_LIMIT_PER_MINUTE=60, APP_ENV="development")
app = create_app(settings=settings, extractor=FixtureExtractor(settings))

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(__import__("os").environ.get("FIXTURE_PORT", "8010")), log_level="warning")
