"""Schemas describing the structured output requested from Gemini.

The model only PROPOSES. Every field here is re-checked by the deterministic
validation engine before it can influence the final brief.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProposedClassification = Literal["confirmed", "unclear", "assumption"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RawRequirement(_Model):
    id: str = Field(description="Short unique id such as R1, R2, R3")
    title: str = Field(description="Concise requirement title, max 10 words")
    description: str = Field(description="What is required, in plain language")
    category: Literal[
        "functional", "non_functional", "content", "design", "technical", "integration",
        "commerce", "authentication", "admin", "seo_marketing", "legal_compliance", "other",
    ] = Field(description="Requirement category")
    proposed_classification: ProposedClassification = Field(
        description="confirmed only when explicitly stated and unambiguous; unclear when vague or partial; assumption when inferred rather than stated"
    )
    source_quote: str = Field(
        description="Exact verbatim substring copied from the client request that supports this requirement. Empty string if inferred with no direct support."
    )
    constraints: list[str] = Field(default_factory=list, description="Constraints or conditions attached to this requirement")
    rationale: str = Field(description="One sentence explaining why this classification was proposed")
    source_id: str = Field(default="", description="Id of the source containing the quote (from the delimited source labels). Empty for single-source requests.")


class RawDeliverable(_Model):
    title: str = Field(description="Deliverable name, e.g. 'Responsive marketing website'")
    description: str = Field(default="", description="Short description of what is delivered")
    source_quote: str = Field(default="", description="Exact verbatim substring from the request, or empty if inferred")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawPreference(_Model):
    aspect: str = Field(description="e.g. visual_style, color, typography, tone, branding, references")
    value: str = Field(description="What the client prefers")
    source_quote: str = Field(description="Exact verbatim substring supporting this preference")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawBudget(_Model):
    mentioned: bool = Field(default=False, description="True if budget, price or cost is mentioned at all")
    amount_text: str = Field(default="", description="Budget as written, e.g. 'around 50k' or '10,000 to 15,000'")
    amount_min: float | None = Field(default=None, description="Lower bound in numeric form if stated")
    amount_max: float | None = Field(default=None, description="Upper bound in numeric form if stated")
    currency: str = Field(default="", description="Currency code or symbol if stated, e.g. INR, USD, Rs, $")
    is_flexible: bool = Field(default=False, description="True if the client indicates flexibility")
    notes: str = Field(default="", description="Any conditions, e.g. 'excluding hosting'")
    source_quote: str = Field(default="", description="Exact verbatim substring mentioning budget")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawTimeline(_Model):
    mentioned: bool = Field(default=False, description="True if any timeline, deadline or duration is mentioned")
    deadline_text: str = Field(default="", description="Deadline as written, e.g. 'by 15 March' or 'before Diwali'")
    deadline_iso: str = Field(default="", description="ISO date YYYY-MM-DD only if a fully specified calendar date is stated; otherwise empty")
    duration_text: str = Field(default="", description="Duration as written, e.g. 'in 6 weeks' or 'within 2 months'")
    is_fixed: bool = Field(default=False, description="True if the client states the date is fixed/hard")
    notes: str = Field(default="")
    source_quote: str = Field(default="", description="Exact verbatim substring mentioning timeline")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawConstraint(_Model):
    title: str = Field(description="Short constraint title")
    description: str = Field(default="")
    source_quote: str = Field(description="Exact verbatim substring from the request")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawIntegration(_Model):
    name: str = Field(description="Integration or third-party service name")
    purpose: str = Field(default="", description="What the integration should do")
    source_quote: str = Field(description="Exact verbatim substring from the request")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawExclusion(_Model):
    title: str = Field(description="Short title of what is explicitly NOT wanted")
    description: str = Field(default="")
    source_quote: str = Field(description="Exact verbatim substring from the request")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawAmbiguity(_Model):
    quote: str = Field(description="Exact verbatim substring containing the vague wording")
    term: str = Field(description="The vague word or phrase")
    why: str = Field(description="Why this is ambiguous and what decision is needed")
    source_id: str = Field(default="", description="Id of the source containing the quote")


class RawContradiction(_Model):
    quote_a: str = Field(description="Exact verbatim substring of the first statement")
    quote_b: str = Field(description="Exact verbatim substring of the conflicting statement")
    explanation: str = Field(description="How the two statements conflict")
    source_a: str = Field(default="", description="Id of the source containing quote_a")
    source_b: str = Field(default="", description="Id of the source containing quote_b")


class RawQuestion(_Model):
    question: str = Field(description="A specific, actionable question the client must answer")
    why: str = Field(default="", description="Why the answer changes scope, cost or timeline")
    related_to: str = Field(default="", description="Requirement id, topic or 'overall'")


class RawProject(_Model):
    title: str = Field(description="A short working project title derived from the request")
    project_type: Literal[
        "business_website", "ecommerce", "mobile_app", "saas", "ai_application", "general_software"
    ] = Field(description="Best matching project category")
    project_type_reason: str = Field(default="", description="Brief reason for the chosen category")
    objective: str = Field(description="One or two sentence statement of the client's main goal")
    objective_quote: str = Field(default="", description="Exact verbatim substring supporting the objective, or empty")
    summary: str = Field(default="", description="Two to three sentence neutral summary of the request")


class ExtractionResult(_Model):
    """Top-level JSON object returned by Gemini."""

    project: RawProject
    requirements: list[RawRequirement] = Field(default_factory=list)
    deliverables: list[RawDeliverable] = Field(default_factory=list)
    design_preferences: list[RawPreference] = Field(default_factory=list)
    budget: RawBudget = Field(default_factory=RawBudget)
    timeline: RawTimeline = Field(default_factory=RawTimeline)
    constraints: list[RawConstraint] = Field(default_factory=list)
    integrations: list[RawIntegration] = Field(default_factory=list)
    exclusions: list[RawExclusion] = Field(default_factory=list)
    ambiguities: list[RawAmbiguity] = Field(default_factory=list)
    contradictions: list[RawContradiction] = Field(default_factory=list)
    open_questions: list[RawQuestion] = Field(default_factory=list)
