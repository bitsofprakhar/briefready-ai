# BriefReady AI — Implementation Roadmap

> Build what clients mean, not what developers assume.
> **Core philosophy:** AI proposes. Code verifies.

Team OneCoder · CodeWarriors India Round 2

This file is the living implementation checklist. Every phase is marked complete only after the
code is written, tested and verified locally.

---

## Status legend

- [x] Complete and verified
- [ ] Not started / in progress

---

## Phase 1 — Project foundation

- [x] Inspect existing directory (only the roadmap PDF was present; preserved untouched)
- [x] Monorepo layout: `backend/`, `frontend/`, `deployment/`, `docs/`
- [x] Backend package: `app/main.py`, `config.py`, `schemas/`, `routes/`, `services/`, `templates/`, `utils/`
- [x] Services: `input_processor.py`, `ai_extractor.py`, `validation_engine.py`, `intelligence_engine.py`, `question_engine.py`, `brief_generator.py` (+ `pipeline.py` orchestrator)
- [x] Backend tests folder, pinned `requirements.txt`, `Dockerfile`, `.env.example`
- [x] Frontend: `src/{components,pages,hooks,services,types,utils}`, `Dockerfile`, `package.json`, Vite + TS + Tailwind + ESLint
- [x] Root: `deployment/Caddyfile`, `docs/`, `docker-compose.yml`, `.gitignore`, `ROADMAP.md`, `README.md`
- [x] Development scripts (Makefile / npm scripts / pytest config)
- [x] Environment variable contract documented

## Phase 2 — Input processing

- [x] Accept unstructured text; reject empty / whitespace-only / oversized input (422 with structured error)
- [x] Preserve original text; build normalised processing text separately (evidence always maps to original)
- [x] Mask emails, phone numbers, credentials/tokens/API keys, card-like numbers, URLs with credentials before Gemini calls
- [x] Reversible mapping so source evidence is restored in output
- [x] Prompt-injection defences (untrusted-data delimiters, instruction neutralisation, injection signal detection)
- [x] No raw client request or PII in logs (structured safe logging only)

## Phase 3 — AI requirement extraction

- [x] Official Google Gemini SDK, configurable `GEMINI_MODEL`, backend-only credentials
- [x] Structured JSON output validated with Pydantic schemas
- [x] Extracts project type, objective, functional & non-functional requirements, deliverables, design preferences, budget, timeline, constraints, integrations, exclusions, ambiguities, contradictions, exact source quotes
- [x] Every requirement: unique ID, title, description, category, proposed classification, exact quote, constraints, rationale
- [x] Inferred items never presented as confirmed facts (proposed classification is advisory only)
- [x] Graceful handling of malformed output, timeouts, rate limits, service failures (retries with backoff, structured errors)

## Phase 4 — Requirement validation engine

- [x] Evidence verification: every quote located in original input; start/end positions recorded; fabricated/altered/unsupported quotes flagged
- [x] Interpretation validation: numbers, budgets, dates, deadlines, negations, exclusions, unsupported additions, conflicting constraints
- [x] Ambiguity detection for vague terms (modern, premium, quickly, ASAP, user-friendly, affordable, scalable, fast, simple, professional, around, …)
- [x] Contradiction detection for basic conflicts with generated clarification prompts (limitations documented honestly)
- [x] Final classification: Confirmed / Unclear / Missing; unsupported AI claims never enter confirmed scope

## Phase 5 — Requirement intelligence engine

- [x] JSON templates: business website, e-commerce, mobile application, SaaS, AI application, general software
- [x] Categories, applicability conditions, decision dependencies, priority rules
- [x] Validated requirements compared against applicable template
- [x] Confirmed scope separated from optional recommendations (no automatic payment requirement for a portfolio site)

## Phase 6 — Clarification question engine

- [x] Questions linked to unclear requirements, contradictions and missing decisions
- [x] Priority ranking: Blocker / High / Medium
- [x] Deduplication and specificity (no generic "tell me more" questions)
- [x] "Why this matters" explanation per question

## Phase 7 — Structured brief generation

- [x] Brief generated from validated requirements (not free-form AI summarisation)
- [x] Includes title, overview, original request, confirmed, unclear, missing, exclusions, contradictions, deliverables checklist, budget & timeline, prioritised questions
- [x] Unconfirmed features never appear in confirmed deliverables
- [x] Editable Markdown; copy uses latest edited version; restore draft

## Phase 8 — Backend API

- [x] `GET /api/health`
- [x] `POST /api/analyze` orchestrating input processing → extraction → validation → intelligence → questions → brief
- [x] Response includes project info, original request, confirmed/unclear/missing, contradictions, evidence + positions, deliverables, questions, brief, validation warnings, stage reports
- [x] Appropriate HTTP status codes and structured errors
- [x] Business logic in services; optional NDJSON progress stream (`Accept: application/x-ndjson`) reports real stage completion

## Phase 9 — Premium frontend and UI/UX

- [x] Editorial workspace aesthetic: warm off-white, navy/charcoal, refined teal, muted amber, red; thin borders; restrained shadows
- [x] Screen 1: request workspace (brand, tagline, explanation, large input, sample requests, character count, privacy notice, examples)
- [x] Screen 2: split analysis workspace with real source highlights, linked selection, Confirmed / Needs Clarification / Missing Decisions, expandable rationale, contradictions, Decision Centre with Copy Questions
- [x] Screen 3: document-style brief editor with editable title/body, deliverables checklist, pending decisions, questions, original request, Copy Brief, restore draft
- [x] Loading indicator driven by real backend stage completion (no fake progress)
- [x] Actionable error states preserving input with retry

## Phase 10 — End-to-end integration

- [x] React ↔ FastAPI wired with real analysis (no mocks in production path)
- [x] Highlights use actual positions from backend
- [x] Missing decisions never shown as confirmed
- [x] Deliverables derived from confirmed scope
- [x] Edits and copy use latest edited version
- [x] Errors handled without crashes; no authentication required
- [x] Full browser flow exercised (Playwright + Chrome) through the real pipeline with a controlled extraction
      fixture — screenshots in `docs/screenshots/`
- [x] Live Gemini end-to-end run through the UI (Vite :5173 → FastAPI :8001 → real Gemini) — Playwright script `scripts/e2e_live.mjs`: **27/27 checks passed**; live screenshots in `docs/screenshots-live/`

## Phase 11 — Testing and quality assurance

- [x] Backend unit tests: input processing, masking, validation engine, intelligence engine, question engine, brief generator, extractor error handling
- [x] Controlled extraction fixtures: fabricated quotes, unsupported interpretations, vague deadlines, exclusions, missing decisions, irrelevant template requirements, duplicate questions, invalid Gemini output
- [x] 20+ diverse real-input test requests (24 cases: bakery, gym, portfolio, e-commerce, mobile app, AI chatbot, SaaS, vague, detailed, contradictions, exclusions, sensitive info, multiple budgets, exact deadlines, prompt injection, fabricated quotes, unsupported interpretations, general software)
- [x] Frontend tests (Vitest) for brief editing/copy, evidence highlighting, error handling
- [x] Lint, type-check and production build pass
- [x] Actual results recorded in `docs/TESTING.md` — **138 backend passed (incl. 4 live Gemini), 27 frontend passed, lint/typecheck/build clean; 12 real-world requests run against live Gemini**
- [x] Live Gemini tests (`tests/test_live_gemini.py`) executed — **4 passed** against `gemini-2.5-flash`
- [x] 12 real-world client requests run against live Gemini (`scripts/eval_real.py`); 14 bugs found in extraction/validation/classification/gap detection, fixed and regression-tested (`tests/test_live_regressions.py`, 19 tests)
- [x] Brief editing and copying verified live in the browser (edited title, note, checklist tick, clipboard content, draft restore after reload)

## Phase 12 — Security and reliability

- [x] Backend-only credentials, `.env` git-ignored, `.env.example` only
- [x] Input masking, size limits, rate limiting, CORS restriction
- [x] Controlled retries with exponential backoff, request timeouts
- [x] Safe rendering (no raw HTML injection), no raw request logging, stateless (no storage)
- [x] HTTPS via Caddy, pinned dependencies
- [x] Honest documentation of masking & rule-based validation limitations

## Phase 13 — AWS deployment

- [x] Production Dockerfiles (multi-stage frontend), Compose, Caddyfile
- [x] Production stack verified locally (images built, both containers healthy, SPA + `/api` through Caddy, structured 422, security headers, backend port not published)
- [x] `docs/DEPLOYMENT.md` written: instance sizing (t3.micro), security groups, Docker install, env, DNS, HTTPS, verification, updates, expected costs (~US$10–12/month), troubleshooting
- [ ] Ubuntu EC2 provisioned, Docker installed, stack started (requires user AWS access/approval)
- [ ] Domain + HTTPS verified from public network (requires user domain/DNS)

## Phase 14 — GitHub and hackathon submission

- [x] Complete README: overview, problem, solution, architecture, stack, features, setup, env, AWS, API docs, testing, limitations
- [x] `docs/` submission pack: `SUBMISSION.md`, `SUBMISSION_PDF_CONTENT.md`, `ARCHITECTURE.md`, `API.md`, `TESTING.md`, `DEPLOYMENT.md`, `SECURITY.md`
- [x] Screenshots captured from the running app into `docs/screenshots/` (real pipeline + controlled extraction fixture; to be refreshed from the live keyed deployment)
- [ ] Public GitHub repository published (requires user approval)
- [ ] Round 2 submission PDF exported from `docs/SUBMISSION_PDF_CONTENT.md` with the final URLs (requires user approval)

---

## Round 2 scope guardrails

Included: the single stateless analysis workflow (input → extraction → validation → intelligence → questions → brief → edit/copy).
Explicitly excluded: login/registration/profiles, subscriptions, payments, database, persistent history, collaboration,
multimodal uploads, agents, unrelated integrations, automatic clarification re-analysis, scope-change comparison (Round 3).

## Deviations & decisions log

- **Progress reporting:** `POST /api/analyze` returns plain JSON by default and streams NDJSON stage events when the
  client sends `Accept: application/x-ndjson`. This keeps the documented API contract while letting the loading screen
  reflect genuinely completed backend stages instead of simulated progress.
- **Rate limiting:** in-memory sliding-window limiter (single EC2 instance, stateless MVP); resets on restart.
- **Brief editing:** Markdown textarea editor with live preview rather than a rich-text editor (reliability + copy fidelity).
- **SDK version:** `google-genai` upgraded from 1.5.0 to 3.12.0 (pinned) during development because the current API and
  `thinking_budget` config required it; `pydantic` pinned to 2.14.4 accordingly.
- **Dev-only fixture server:** `scripts/fixture_server.py` runs the real FastAPI app with a controlled extraction fixture
  for UI screenshots/visual verification when no Gemini key is available. It is not part of the production path.
- **Fixture-based UI capture found a real bug:** phone-number digits were counted as multiple budget figures; fixed by
  restricting amount parsing to budget-like sentences and adding a regression test.
- **`scripts/.shotdeps/`** holds the local Playwright helper used only for screenshots and is git-ignored.
- **Live verification done:** 4 live tests, 12 live requests, 27-check browser E2E. **Not yet done:** AWS provisioning (needs AWS access + approval),
  GitHub publication and PDF submission (need approval).
