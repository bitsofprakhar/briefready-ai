import type { AnalysisResponse, Requirement } from "../types/analysis";

export const ORIGINAL_TEXT =
  "I need a modern website for my bakery with an online menu and a contact form. " +
  "I want online payments but customers should not pay through the website. " +
  "We don't need a blog. Budget is around 50k.";

function spanOf(text: string, sub: string) {
  const start = text.indexOf(sub);
  return { start, end: start + sub.length, text: sub };
}

const menuSpan = spanOf(ORIGINAL_TEXT, "with an online menu");
const formSpan = spanOf(ORIGINAL_TEXT, "a contact form");
const modernSpan = spanOf(ORIGINAL_TEXT, "a modern website");
const payASpan = spanOf(ORIGINAL_TEXT, "I want online payments");
const payBSpan = spanOf(ORIGINAL_TEXT, "customers should not pay through the website");
const blogSpan = spanOf(ORIGINAL_TEXT, "We don't need a blog");

export const confirmedReq: Requirement = {
  id: "R1",
  title: "Online menu",
  description: "Display the bakery menu on the website",
  category: "functional",
  proposed_classification: "confirmed",
  final_classification: "confirmed",
  source_quote: "with an online menu",
  quote_status: "verified",
  evidence: [menuSpan],
  constraints: [],
  rationale: "Stated explicitly.",
  classification_reasons: ["Exact source quote found in the request."],
  is_inferred: false,
  ambiguity_terms: [],
  review_flags: [],
};

export const confirmedReq2: Requirement = {
  ...confirmedReq,
  id: "R2",
  title: "Contact form",
  description: "Visitors can send enquiries",
  source_quote: "a contact form",
  evidence: [formSpan],
};

export const unclearReq: Requirement = {
  id: "R3",
  title: "Modern design",
  description: "Modern looking design",
  category: "design",
  proposed_classification: "confirmed",
  final_classification: "unclear",
  source_quote: "a modern website",
  quote_status: "verified",
  evidence: [modernSpan],
  constraints: [],
  rationale: "Stated but vague.",
  classification_reasons: ["Contains vague wording: modern."],
  is_inferred: false,
  ambiguity_terms: ["modern"],
  review_flags: ["vague_wording"],
};

export const fabricatedReq: Requirement = {
  ...unclearReq,
  id: "R4",
  title: "Loyalty program",
  description: "Add loyalty points",
  category: "functional",
  source_quote: "",
  quote_status: "fabricated",
  evidence: [],
  ambiguity_terms: [],
  review_flags: ["quote_fabricated"],
  classification_reasons: ["The proposed source quote does not exist in the request."],
  is_inferred: true,
};

export const BRIEF_MARKDOWN = `# Bakery Website

**Project type:** Business website
**Status:** Draft for client confirmation.

## Overview
A website for the bakery.

## Confirmed requirements
### R1 · Online menu
*Functional* — Display the bakery menu on the website

> “with an online menu”

### R2 · Contact form
*Functional* — Visitors can send enquiries

> “a contact form”

## Needs clarification
- **R3 · Modern design** (unclear) — Modern looking design

## Missing decisions
- **Budget range** (High) — No budget stated.

## Deliverables checklist
- [ ] Online menu — Display the bakery menu on the website
- [ ] Contact form — Visitors can send enquiries

## Clarification questions
1. **[High]** What does 'modern' mean for this brand?

## Original client request
> ${ORIGINAL_TEXT}
`;

export const analysisFixture: AnalysisResponse = {
  request_id: "req123456789",
  original_request: ORIGINAL_TEXT,
  project: {
    title: "Bakery Website",
    project_type: "business_website",
    project_type_label: "Business website",
    project_type_reason: "Matches business website signals.",
    objective: "Create a website for a local bakery.",
    objective_verified: true,
    summary: "Bakery website with menu and contact form.",
    template_key: "business_website",
    template_name: "Business website",
  },
  confirmed_requirements: [confirmedReq, confirmedReq2],
  unclear_requirements: [unclearReq, fabricatedReq],
  missing_decisions: [
    {
      id: "MD-1",
      key: "budget_range",
      title: "Budget range",
      category: "commerce",
      description: "No budget is stated in the request.",
      why_it_matters: "Without a budget the scope cannot be sized.",
      priority: "high",
      suggested_question: "What budget range have you set aside for this project?",
      related_requirement_ids: [],
      source: "validation",
    },
    {
      id: "MD-2",
      key: "pages_structure",
      title: "Pages and site structure",
      category: "content",
      description: "Which pages the website needs.",
      why_it_matters: "Page count drives design effort.",
      priority: "medium",
      suggested_question: "Which pages should the website include?",
      related_requirement_ids: [],
      source: "template",
    },
  ],
  contradictions: [
    {
      id: "CON-1",
      title: "Online payments requested but website payments ruled out",
      description: "The request asks for online payments, but also says customers should not pay through the website.",
      quote_a: "I want online payments",
      quote_b: "customers should not pay through the website",
      evidence_a: payASpan,
      evidence_b: payBSpan,
      severity: "blocker",
      related_requirement_ids: [],
      detected_by: "rules",
    },
  ],
  exclusions: [
    {
      id: "EX-1",
      title: "Blog",
      description: "No blog",
      source_quote: "We don't need a blog",
      quote_status: "verified",
      evidence: [blogSpan],
    },
  ],
  deliverables: [
    { id: "D-1", title: "Online menu", description: "Display the bakery menu on the website", included: true, source_requirement_ids: ["R1"], note: "" },
    { id: "D-2", title: "Contact form", description: "Visitors can send enquiries", included: true, source_requirement_ids: ["R2"], note: "" },
  ],
  recommendations: [
    { id: "REC-1", title: "Privacy-friendly analytics", description: "Add visitor analytics.", category: "recommendation", priority: "medium", rationale: "Useful after launch.", related_decision_id: "" },
  ],
  questions: [
    {
      id: "Q-1",
      priority: "blocker",
      kind: "contradiction",
      question: "Should customers complete payments through the website, or only submit orders and pay outside the website?",
      why_it_matters: "The two statements conflict; scope cannot be confirmed until the client chooses.",
      related_requirement_ids: [],
      related_decision_id: "",
      source_quotes: ["I want online payments", "customers should not pay through the website"],
    },
    {
      id: "Q-2",
      priority: "high",
      kind: "missing_decision",
      question: "What budget range have you set aside for this project, and what must be included within it?",
      why_it_matters: "Without a budget range the scope cannot be sized.",
      related_requirement_ids: [],
      related_decision_id: "MD-1",
      source_quotes: [],
    },
    {
      id: "Q-3",
      priority: "medium",
      kind: "unclear_requirement",
      question: "What does 'modern' mean for this brand — can you share 2–3 reference websites?",
      why_it_matters: "Design direction is subjective.",
      related_requirement_ids: ["R3"],
      related_decision_id: "",
      source_quotes: ["I need a modern website for my bakery"],
    },
  ],
  design_preferences: [],
  budget: {
    mentioned: true,
    amount_text: "around 50k",
    amount_min: 50000,
    amount_max: 50000,
    currency: "INR",
    is_flexible: false,
    notes: "",
    source_quote: "Budget is around 50k",
    quote_status: "verified",
    evidence: [spanOf(ORIGINAL_TEXT, "Budget is around 50k")],
    review_notes: [],
  },
  timeline: {
    mentioned: false,
    deadline_text: "",
    deadline_iso: "",
    duration_text: "",
    is_fixed: false,
    notes: "",
    source_quote: "",
    quote_status: "absent",
    evidence: [],
    review_notes: [],
  },
  integrations: [],
  constraints: [],
  brief: { title: "Bakery Website", markdown: BRIEF_MARKDOWN },
  validation_warnings: [
    { code: "quote_fabricated", message: "Requirement R4: source quote was not found in the request and was rejected.", severity: "error", related_id: "R4" },
  ],
  stages: [
    { stage: "input_processing", label: "Understanding the request", status: "completed", duration_ms: 2, detail: "220 characters" },
    { stage: "ai_extraction", label: "Extracting requirements", status: "completed", duration_ms: 1800, detail: "4 candidate requirements" },
    { stage: "evidence_validation", label: "Checking evidence and meaning", status: "completed", duration_ms: 3, detail: "2 confirmed" },
    { stage: "requirement_intelligence", label: "Detecting gaps and decisions", status: "completed", duration_ms: 4, detail: "2 missing" },
    { stage: "question_generation", label: "Preparing clarification questions", status: "completed", duration_ms: 1, detail: "3 questions" },
    { stage: "brief_generation", label: "Preparing the brief", status: "completed", duration_ms: 2, detail: "1 deliverable" },
  ],
  input_stats: { characters: ORIGINAL_TEXT.length, words: 36, masked_total: 0, masked_counts: {}, injection_signals: 0 },
  extraction_meta: { model: "gemini-2.5-flash", attempts: 1, duration_ms: 1800, repaired_json: false },
};
