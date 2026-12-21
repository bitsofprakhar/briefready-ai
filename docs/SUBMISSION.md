# Round 2 Submission Materials — BriefReady AI

**Team OneCoder** · CodeWarriors India — Round 2

| Item | Value |
| --- | --- |
| Public project URL | `_to be filled after AWS deployment_` |
| Public repository URL | `_to be filled after the repository is published_` |
| Tagline | Build what clients mean, not what developers assume. |
| Core philosophy | AI proposes. Code verifies. |

> Nothing has been published or submitted externally yet. Fill the two URLs above once the EC2 deployment and
> GitHub push are approved and completed, then export the PDF from
> [SUBMISSION_PDF_CONTENT.md](SUBMISSION_PDF_CONTENT.md).

---

## 1. Problem

Freelancers and software teams receive vague, incomplete and ambiguous client requests. Reading them literally
leads to wrong assumptions, scope mismatches, unpaid rework and delays. A generic chatbot or "summarise this"
wrapper makes it worse: it produces confident prose that is not tied to what the client actually said.

## 2. Solution

BriefReady AI converts unstructured client communication into an evidence-backed, structured and actionable
project brief **before development begins**:

1. Paste an unstructured client request — no registration.
2. Gemini proposes structured requirements, deliverables, budget, timeline, exclusions, ambiguities and
   contradictions, each with a verbatim source quote.
3. A deterministic Python validation engine locates every quote in the original request (character positions),
   checks numbers, negations, unsupported additions, vague wording and basic contradictions, and decides the
   final classification. Unsupported AI claims can never enter confirmed scope.
4. A requirement-intelligence engine compares validated requirements against a JSON template for the project
   type (business website, e-commerce, mobile app, SaaS, AI application, general software) to surface missing
   decisions and separate optional recommendations from confirmed scope.
5. A question engine produces prioritised (Blocker / High / Medium), deduplicated, specific questions linked to
   the ambiguity, contradiction or missing decision they resolve.
6. A structured Markdown brief is generated from validated data only — deliverables come only from confirmed
   scope. The user can review, edit, tick the checklist, copy the brief or copy the questions.

## 3. What is genuinely built (not a wrapper)

- **Separate modules per stage** — `input_processor`, `ai_extractor`, `evidence`, `validation_engine`,
  `lexicons`, `intelligence_engine`, `question_engine`, `brief_generator`, `pipeline`; the AI call is one module
  of nine.
- **Real evidence verification** — exact / normalised / partial / fabricated quote status, character offsets,
  no snapping to unrelated text, placeholder restoration for masked values.
- **Real deterministic checks** — numeric support, negation handling, unsupported additions, 30+ vague terms with
  context resolution, 5 rule-based contradiction pairs, budget/timeline verification (ISO date support checks,
  multiple-budget detection that ignores phone numbers and dates).
- **Real templates** — 6 project types × 9–10 decisions each, applicability conditions, decision dependencies,
  priority escalation rules, optional recommendations that are never mixed into scope.
- **Real question ranking** — linked, deduplicated (Jaccard), grouped Blocker → High → Medium, with "why it
  matters".
- **Real streaming of stage completion** — the loading screen marks a stage done only when the backend reports it.
- **Real editing and copy** — Markdown editor + live preview, checklist ticks written into the Markdown, copy
  always uses the latest edits, local draft restore.

## 4. Technology

| Layer | Stack |
| --- | --- |
| Frontend | React 18, TypeScript, Vite 6, Tailwind CSS 3, Lucide React, Framer Motion, react-markdown |
| Backend | Python 3.12, FastAPI, Pydantic v2, official `google-genai` SDK, Pytest, Ruff |
| Intelligence | Gemini structured JSON extraction, deterministic Python validation, JSON templates, rule-based question ranking |
| Deployment | AWS EC2 Ubuntu, Docker, Docker Compose, Caddy 2 (automatic HTTPS) |

## 5. Completed features (verified locally)

- [x] Screen 1 — request workspace: branding, tagline, explanation, large input, 6 sample requests, character
      counter, privacy notice, supported examples, no login
- [x] Input processing: size limits, normalisation, masking (email, phone, credential, API key, card, URL,
      IFSC, UPI), reversible mapping, injection screening, delimiter neutralisation, no raw logging
- [x] Gemini structured extraction with configurable model, Pydantic schema, timeout, retries with backoff,
      JSON repair, structured error mapping
- [x] Validation engine: evidence status + spans, interpretation checks, ambiguity detection, contradiction
      detection, final Confirmed/Unclear classification, budget & timeline verification
- [x] Intelligence engine: 6 JSON templates, applicability, coverage, priority rules, missing decisions,
      optional recommendations
- [x] Question engine: linked, ranked, deduplicated, "why it matters", Copy questions
- [x] Brief generator: all required sections, deliverables from confirmed scope only, unresolved items visible
- [x] Screen 2 — split workspace with real highlights, linked selection, three separate sections, expandable
      reasoning, contradictions, Decision centre
- [x] Screen 3 — brief editor: editable title + Markdown, live preview, checklist synced to Markdown, pending
      decisions, open questions, Copy brief, save/restore/reset local draft
- [x] Real-stage loading indicator; actionable error states preserving input with retry
- [x] `GET /api/health`, `POST /api/analyze` (JSON and NDJSON stream), structured errors
- [x] Docker production stack (multi-stage frontend build, Caddy serving SPA + `/api` proxy, backend not
      published), verified locally
- [x] 114 backend tests + 25 frontend tests passing; lint, typecheck and production build clean

**Not yet verified:** live Gemini calls end-to-end (no API key available during development) and the public AWS
deployment. Both are prepared and documented.

## 6. Changes from Round 1

| Area | Round 1 | Round 2 |
| --- | --- | --- |
| Core philosophy | AI proposes, code verifies | **Retained** — validation is still deterministic Python |
| Architecture | Single analysis flow | **Retained and deepened** — pipeline split into nine modules, evidence locator shared across rules, templates as JSON data |
| UI/UX | Generic dashboard | **Evidence-focused editorial workspace**: original request with real positioned highlights linked to requirements; three separate classification sections; Decision centre; document-style brief editor; no numeric status cards or fake readiness scores |
| Evidence | Quotes shown as text | Quotes verified against the original with status (verified / normalised / partial / fabricated / absent) and character offsets used for real highlights |
| Intelligence | Basic gap list | Project-type templates with applicability, coverage, priority rules, exclusions, optional recommendations kept out of scope |
| Questions | Flat list | Linked, deduplicated, Blocker/High/Medium, specific, with "why it matters" and Copy questions |
| Loading | Static spinner | Real per-stage completion streamed from the backend (NDJSON); no simulated progress |
| Editing | Copy only | Markdown editor + live preview, editable title, checklist synced to Markdown, draft restore, copy always uses latest edits |
| Security | — | Masking before AI calls, injection screening, size limits, rate limiting, retries/backoff, restricted CORS, security headers, structured errors, no raw logging |
| Deployment | — | Production Dockerfiles, Compose, Caddy with automatic HTTPS, AWS runbook |

**Deferred (deliberately, per roadmap):** automatic clarification re-analysis, persistent history, multimodal
uploads, scope-change comparison.

**Additional deviations:** (1) `POST /api/analyze` streams NDJSON stage events when the client sends
`Accept: application/x-ndjson`, while keeping plain JSON as the default contract; (2) the brief editor uses a
Markdown textarea + preview instead of a rich-text editor; (3) rate limiting is in-memory (single instance).

## 7. Actual screenshots

See [docs/screenshots/](screenshots/):

| File | Shows |
| --- | --- |
| `01-request-workspace.png` | Screen 1 — request workspace |
| `02-request-workspace-filled.png` | Sample request loaded into the input |
| `04-analysis-workspace.png` | Screen 2 — full workspace (highlights, contradictions, three sections, Decision centre, recommendations) |
| `05-evidence-linked.png` | Requirement selected → its evidence highlighted in the original text |
| `06-classification-details.png` | Expandable evidence + classification reasoning with character positions |
| `07-decision-centre.png` | Ranked questions with links and "why it matters" |
| `08-brief-editor.png` | Screen 3 — Markdown editor + live document preview |

Capture note: the workspace/editor screenshots were taken through the real FastAPI pipeline running with a
controlled extraction fixture (`scripts/fixture_server.py`) because no Gemini API key was available in the
capture environment. Validation, intelligence, questions and brief generation are the real production code; only
the Gemini call was replaced. Replace these with live-AI screenshots after the first keyed run (the capture
script `scripts/capture.mjs` produces the same files).

## 8. Three meaningful Round 3 improvements

1. **Dynamic client clarification loop** — accept the client's answers to the prioritised questions, update
   requirement classifications, resolve missing decisions and regenerate the brief automatically, so the
   document converges on agreed scope without manual re-pasting.
2. **Multimodal requirement intelligence** — analyse PDFs, screenshots, wireframes, documents and meeting
   transcripts alongside text, with the same evidence-position verification extended to page/region references.
3. **Scope change intelligence** — compare an earlier brief with an updated request or brief, detect scope creep
   and added/removed/changed requirements and deliverables, and show the cost/timeline impact.

These are intentionally not implemented in Round 2.

## 9. How to run locally (short form)

```bash
# Backend
cd backend && python -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt
cp .env.example .env   # set GEMINI_API_KEY
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend && npm install && npm run dev     # http://localhost:5173
```

Full instructions, environment variables, API reference and the AWS runbook are in the root
[README.md](../README.md) and [docs/](.).
