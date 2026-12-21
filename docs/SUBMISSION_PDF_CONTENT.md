# BriefReady AI — Round 2 Submission (PDF content)

> Export this content to PDF for submission after the public URL and repository URL are filled in.
> Everything below reflects the actual implementation. Items marked **[pending]** require the API key,
> AWS deployment or GitHub publication and must be updated before submission.

---

## Cover

**BriefReady AI** — Build what clients mean, not what developers assume.
Team OneCoder · CodeWarriors India · Round 2
Live project: **[pending — public URL after AWS deployment]**
Public repository: **[pending — GitHub URL after publication]**

---

## 1. Problem statement

Freelancers and software teams receive vague, incomplete and contradictory client requests. Treating them
literally causes incorrect assumptions, scope mismatches, unpaid rework and delays. Generic AI summarisation
makes the problem worse because it produces confident text that is not traceable to the client's actual words.

## 2. Our solution

BriefReady AI converts unstructured client communication into an evidence-backed project brief before
development begins. The core principle is **AI proposes. Code verifies.**

A visitor pastes a request (no sign-up). The system:

1. Masks sensitive details and screens for prompt injection.
2. Uses Google Gemini to propose structured requirements with verbatim source quotes.
3. Verifies every quote against the original request in Python, checks numbers, negations and unsupported
   additions, flags vague wording and contradictions, and decides the final classification.
4. Compares validated requirements with a project-type template to find missing decisions.
5. Ranks specific clarification questions as Blocker / High / Medium.
6. Generates an editable Markdown brief whose deliverables come only from confirmed scope.

## 3. Key features

- **Evidence-focused workspace** — original request with real highlights positioned from verified character
  offsets; selecting a requirement highlights its evidence and vice versa.
- **Confirmed scope / Needs clarification / Missing decisions** as separate sections with expandable reasoning.
- **Contradiction detection** — e.g. "online payments requested" vs "customers should not pay through the
  website", quoted from both sides.
- **Decision centre** — prioritised, deduplicated, specific questions with "why it matters" and Copy questions.
- **Brief editor** — Markdown source and live document preview, editable title, interactive deliverables
  checklist, pending decisions, open questions, Copy brief and local draft restore.
- **Honest progress** — six stages are marked complete only when the backend reports completion.
- **Actionable errors** — input, network, rate limit, timeout, invalid AI response; text preserved; retry.
- **Privacy by design** — stateless, no database, no raw request logging, masking before AI calls.

## 4. Architecture

```
Public user ── HTTPS ──► Caddy (serves React bundle, proxies /api)
                              └──► FastAPI
                                     ├─ input_processor      validate · normalise · mask · injection screen
                                     ├─ ai_extractor         Gemini structured JSON · retries · timeouts
                                     ├─ validation_engine    evidence positions · numbers · negations · vague terms · contradictions
                                     ├─ intelligence_engine  JSON templates → missing decisions · recommendations
                                     ├─ question_engine      linked · ranked · deduplicated questions
                                     └─ brief_generator      Markdown brief + deliverables from confirmed scope
                                            └──► Google Gemini API (egress only)
```

Every stage is a separate backend module. The AI is one component of the system, not the system itself.

## 5. Technology stack

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS 3, Lucide React, Framer Motion, react-markdown
- **Backend:** Python 3.12, FastAPI, Pydantic v2, official Google Gemini SDK (`google-genai`), Pytest, Ruff
- **Intelligence:** Gemini structured extraction, deterministic Python validation, rule-based ambiguity and gap
  detection, project-specific JSON templates, question prioritisation
- **Deployment:** AWS EC2 (Ubuntu), Docker, Docker Compose, Caddy 2 with automatic HTTPS

## 6. How validation works (the differentiator)

| Check | What it does | Effect |
| --- | --- | --- |
| Evidence verification | Finds each quote in the original request; records character positions; distinguishes exact, normalised, partial (only a fragment exists), fabricated and absent quotes | Only verified quotes can support confirmed scope |
| Interpretation checks | Numbers in the description must appear in the quote; negations must match; negated statements cannot be functional requirements; descriptions that add detail absent from the request are flagged | Flagged items move to Needs clarification |
| Ambiguity detection | 30+ vague terms (modern, premium, quickly, ASAP, user-friendly, affordable, scalable, fast, simple, professional, around, etc.) unless resolved by a concrete measure or reference in the same sentence | Item downgraded; specific question generated |
| Contradiction detection | Rule pairs for common conflicts (payments, accounts, urgency vs no rush, website, app) plus verified AI-proposed conflicts | Blocker/High question with both quotes |
| Budget & timeline | Figures must be supported; multiple budgets flagged (phone numbers, dates and page counts ignored); calendar dates must match the text | Unsupported figures discarded with a note |
| Final classification | Confirmed = verified evidence + no blocking flags; everything else = Needs clarification; AI "assumption" never confirmed | Unsupported AI claims never enter confirmed scope |

## 7. Implementation details

- **Backend modules:** `config.py`, `main.py`, `schemas/{extraction,analysis}.py`,
  `services/{input_processor,ai_extractor,evidence,lexicons,validation_engine,intelligence_engine,question_engine,brief_generator,pipeline}.py`,
  `templates/*.json` (6 project types), `utils/{masking,text,errors,rate_limit,logging}.py`,
  `routes/{health,analyze}.py`.
- **API:** `GET /api/health`, `POST /api/analyze` (plain JSON, or NDJSON stream with `Accept: application/x-ndjson`
  emitting a `stage` event only after each stage truly completes), structured error codes with correct HTTP
  status codes (413, 422, 429, 502, 503, 504).
- **Reliability:** timeout, retries with exponential backoff for rate limit / 5xx / timeout / malformed JSON,
  JSON repair for code fences and trailing commas, per-IP sliding-window rate limit, restricted CORS, security
  headers, container health checks and restart policies.
- **Frontend:** `RequestWorkspace`, `AnalysisWorkspace` + `EvidenceViewer` + `RequirementCard`,
  `BriefEditor`, hooks `useAnalysis`, `useBriefDraft`, `useCopy`, `useHealth`; typed API client parsing NDJSON;
  highlight builder that resolves overlaps without duplicating text.
- **Deployment:** multi-stage frontend Dockerfile (Node build → Caddy), non-root backend image, Compose where
  only Caddy publishes ports, Caddyfile with automatic HTTPS and security headers, EC2 runbook with instance
  sizing, security groups, DNS and verification steps.

## 8. Testing

| Suite | Actual result |
| --- | --- |
| Backend pytest | 114 passed, 4 skipped (live Gemini tests skip without a key) |
| Backend Ruff | clean |
| Frontend Vitest | 25 passed |
| Frontend typecheck / ESLint / production build | clean / clean / built |
| Docker production stack | built; both containers healthy; SPA, `/api/health`, structured `422` verified through Caddy; backend port not published |

Test coverage includes 24 diverse realistic requests (bakery, gym, portfolio, e-commerce, mobile app, AI
chatbot, SaaS, vague, detailed, contradictions, exclusions, sensitive information, multiple budgets, exact
deadlines, prompt injection, fabricated quotes, unsupported interpretations, general software) and controlled
fixtures for fabricated quotes, unsupported interpretations, vague deadlines, irrelevant template requirements,
duplicate questions, invalid Gemini output and copying edited briefs.

**[pending]** Live Gemini end-to-end results — to be recorded after the first run with `GEMINI_API_KEY`.

## 9. Changes from Round 1

- Retained the architecture separation and the "AI proposes, code verifies" philosophy.
- Redesigned the UI into an evidence-focused editorial workspace with real positioned highlights, linked
  selection, three separate classification sections, expandable reasoning, a Decision centre and a
  document-style brief editor.
- Deepened validation: quote statuses and character offsets, interpretation checks, context-aware ambiguity
  detection, rule-based contradiction detection, budget/timeline verification.
- Added project-type JSON templates with applicability, coverage and priority rules; optional recommendations
  are kept separate from scope.
- Added prioritised, deduplicated, linked questions with Copy questions; real-stage progress streaming;
  editing with live preview, checklist sync and draft restore.
- Added security and reliability controls (masking, injection screening, rate limiting, retries, structured
  errors, no raw logging) and production Docker/Caddy/AWS deployment artefacts.
- Deferred to Round 3: automatic clarification re-analysis, persistent history, multimodal uploads.

## 10. Three major Round 3 improvements

1. **Dynamic client clarification loop** — accept answers to the prioritised questions, update classifications,
   resolve missing decisions and regenerate the brief automatically.
2. **Multimodal requirement intelligence** — analyse PDFs, screenshots, documents and meeting transcripts with
   the same evidence-verification approach.
3. **Scope change intelligence** — compare old and updated briefs, detect scope creep and identify affected
   requirements and deliverables.

## 11. Known limitations (stated honestly)

- Masking is best-effort regex; it does not catch names, prose addresses or arbitrary secrets.
- Validation is rule-based and does not claim comprehensive semantic understanding of every contradiction.
- Extraction quality depends on the Gemini model; the pipeline can reject or downgrade output but cannot
  invent missing requirements.
- Rate limiting is in-memory and per process; there is no persistence by design.
- **[pending]** Public AWS deployment and live-AI verification — update this section with the final URL,
  screenshots from the live site and any measured latency after deployment.

## 12. Links

- Live application: **[pending]**
- GitHub repository: **[pending]**
- Team: OneCoder
