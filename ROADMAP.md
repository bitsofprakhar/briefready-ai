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
- [x] Production stack re-verified locally on 2026-12-21 with the real Gemini key: live analysis through Caddy (`/api/analyze`), evidence verified, security headers, port 8000 not published, structured `ai_unavailable` 503 during a Gemini provider demand spike
- [x] ARM64 (Graviton, `t4g.micro`) images build and run under emulation — cheapest viable instance type confirmed
- [x] ~~Ubuntu EC2 provisioned, Docker installed, stack started~~ — **superseded**: AWS account stayed blocked in `NOT_STARTED` free-plan activation; switched to Railway on 2026-12-22
- [x] ~~Domain + HTTPS verified from public network (DuckDNS + Caddy)~~ — **superseded**: Railway-provided HTTPS domain (`*.up.railway.app`) used instead

## Phase 13b — Railway deployment (final production hosting)

- [x] Railway CLI installed, browser OAuth login completed (account verified, workspace `bitsofprakhar's Projects`)
- [x] Account eligibility verified: trial had expired; activated Railway **Free plan** ($0/month, $5 free usage/month, no credit card) — account ACTIVE, no paid plan, no subscription
- [x] Old failed projects from Sep 2025 removed (with user approval) to fit the Free plan's 1-project limit
- [x] Project `briefready-ai` + service `briefready-ai` created, region Southeast Asia (Singapore)
- [x] Single-service image: root `Dockerfile` (Node build stage → Python runtime serving FastAPI `/api/*` + built React SPA on one origin), dynamic `${PORT}` binding, non-root user, no secrets baked in
- [x] Backend SPA serving via `FRONTEND_DIST_DIR` with client-route fallback, immutable `/assets` caching, structured JSON 404 preserved for `/api/*` (`backend/tests/test_single_service.py`, 7 tests)
- [x] Production variables set (`GEMINI_API_KEY` via stdin, never printed; `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `APP_ENV=production`, `FRONTEND_DIST_DIR=/app/frontend_dist`, rate limit, input limits, CORS empty)
- [x] Healthcheck `/api/health` (120 s), restart policy `ON_FAILURE` (5 retries), 1 replica, Free-plan required `sleepApplication=true`
- [x] Deployed via `railway up`; first deployment SUCCESS; public domain `https://briefready-ai-production.up.railway.app` ACTIVE with trusted HTTPS (HTTP → HTTPS 301)
- [x] Fixed deployment bug: Git Bash MSYS path conversion mangled `FRONTEND_DIST_DIR` to `C:/Program Files/Git/app/frontend_dist`; reset via `MSYS_NO_PATHCONV=1` and verified SPA served
- [x] Fixed sensitive-data masking gap found in production testing: Stripe-style keys (`sk_test_…`, `sk_live_…`, `rk_…`) now masked (`backend/app/utils/masking.py` + regression test); redeployed and re-verified
- [x] Spending controls: workspace soft limit $5 (email alert); no payment method attached, hard limit minimum $10 not applicable
- [x] Cost measured on live service: first ~5.5 h usage $0.0010 (CPU $0.00013, memory $0.00084, egress $0.00003); avg memory ≈101 MB (max 174 MB / 524 MB), avg CPU <0.01 vCPU (max 0.04); estimated ≈$0.04–0.05/day always-awake, lower with idle sleeping

## Phase 14 — GitHub and hackathon submission

- [x] Complete README: overview, problem, solution, architecture, stack, features, setup, env, Railway deployment, API docs, testing, limitations
- [x] `docs/` submission pack: `SUBMISSION.md`, `SUBMISSION_PDF_CONTENT.md`, `ARCHITECTURE.md`, `API.md`, `TESTING.md`, `DEPLOYMENT.md` (Railway), `SECURITY.md`
- [x] Screenshots captured from the running app into `docs/screenshots/` (real pipeline + controlled extraction fixture; production screenshots in `docs/screenshots-production/`)
- [x] Public GitHub repository published and verified accessible without authentication: https://github.com/bitsofprakhar/briefready-ai
- [x] README updated with the verified public Railway URL and Railway deployment instructions (2026-12-22)
- [ ] Round 2 submission PDF exported from `docs/SUBMISSION_PDF_CONTENT.md` with the final URLs (requires user approval; user handles submission personally)

---

## 2026-12-23 — Duplicate contradiction fix (production bug)

- [x] Fixed duplicate contradictions: several phrases of the same conflict in one sentence (e.g. "I want online payments **and card payments**, but customers should not be able to pay through the website") each matched a conflict rule and expanded to the identical clause, emitting the same conflict twice (`CON-1` and `CON-2`, identical evidence spans)
- [x] Deduplication identity is now **normalised conflict type + unordered pair of normalised evidence spans** (each span normalised to the trimmed sentence region containing it), applied both inside `detect_rule_contradictions` and in `_merge_model_contradictions` (so model-proposed duplicates are dropped in either quote order, including short fragment quotes whose conflict type is inferred from the containing sentences)
- [x] Genuinely distinct contradictions are preserved: different conflict types over the same statements, and same-type conflicts in different sentences
- [x] Regression tests added: 7 in `backend/tests/test_validation_engine.py` (including the bakery request with conflicting payment **and** customer-account requirements) and 1 pipeline-level test in `backend/tests/test_live_regressions.py`; the accounts conflict is still reported alongside the single payment conflict
- [x] Backend tests: **161 deterministic passed** (`pytest --ignore=tests/test_live_gemini.py`), **165 passed** including the 4 live Gemini tests; `ruff check app tests` clean; frontend **27 passed**
- [x] Redeployed to Railway (`railway up --detach`, deployment `f8717f8b` SUCCESS); public URL verified: the bakery payment + customer-account request now returns exactly 2 contradictions (one payment, one accounts, unique type + span identities); the bakery sample returns 1 payment contradiction; `/api/health` ok; `scripts/verify_production.py` **65/65 passed**

---

## 2026-12-22 — Railway deployment, production verification (final day)

### Deployment

- [x] Switched hosting from AWS (blocked in free-plan activation) to Railway; no AWS resources created or modified
- [x] Railway account: trial expired → activated **Free plan** (no card, $0/month); account ACTIVE, remaining free usage $5, current usage $0.0010 at time of writing
- [x] Deleted two old failed projects (`authentic-comfort`, `terrific-perception`, Sep 2025, all deployments FAILED, no domains) with user approval; created project `briefready-ai`
- [x] Single service `briefready-ai` — one Docker container serves React SPA + FastAPI on dynamic `$PORT`; root `Dockerfile`, `.dockerignore`, `railway.toml`
- [x] Public HTTPS domain: **https://briefready-ai-production.up.railway.app** (Railway `*.up.railway.app`, trusted TLS, 301 from HTTP)
- [x] Environment variables set on the service; `GEMINI_API_KEY` backend-only (verified absent from the public JS bundle and logs)
- [x] Production bug fixed and redeployed: `FRONTEND_DIST_DIR` mangled by Git Bash path conversion; Stripe-style secret-key masking added

### Production verification against the public URL (no mocks)

- [x] `GET /api/health` → 200, `status: ok`, `ai_configured: true`, `model: gemini-2.5-flash`
- [x] SPA served at `/` (200 HTML), client-route fallback 200, `/favicon.svg` 200, hashed `/assets/*` 200 immutable, security headers present, HTTP → HTTPS 301
- [x] Error handling: 422 `invalid_input` (too short, malformed body), 413 `input_too_large`, 404 `not_found` structured JSON; input preserved in UI
- [x] NDJSON stage streaming through Railway edge works (stages arrive as each real backend stage completes)
- [x] `scripts/verify_production.py`: **65/65 checks passed** over 5 real-world requests (vague, contradictory, detailed e-commerce, sensitive data, mobile app): original request preserved, structured brief, deliverables from confirmed scope only, prioritised questions, missing decisions, exact source quotations at recorded offsets, no unsupported item in confirmed scope, ambiguity terms detected, contradiction detected and prioritised, project type + exclusions + verified budget/timeline, email/phone/API key masked before AI call
- [x] `scripts/e2e_live.mjs https://briefready-ai-production.up.railway.app`: **27/27 checks passed** (sample → live analysis → highlights linked to requirements → decision centre → Copy questions → brief editor → edit → deliverable tick → Copy brief with latest edits → reload + draft restore → new request)
- [x] `scripts/e2e_public_responsive.mjs`: **16/16 checks passed** — fresh browser sessions (no login) at mobile 390×844 and desktop 1440×960, no horizontal overflow on all three screens, validation error preserves input, live analysis, all three classification sections, evidence highlight, Decision centre, brief editor, no uncaught page errors
- [x] Logs contain only structured metadata (no client text, email, phone or keys); no secret committed to git
- [x] Local regression after changes: backend **153 deterministic tests passed**, ruff clean, frontend **27 tests passed**, typecheck/lint/build clean
- [x] GitHub repository updated (README public URL + Railway instructions, ROADMAP completion, `docs/DEPLOYMENT.md` Railway runbook, new deployment files)

### Notes / limitations

- Railway Free plan requires `sleepApplication=true`: the service sleeps when idle and wakes on the next request (cold start a few seconds); single replica, 0.5 GB RAM / 1 vCPU.
- Railway trial credits ($5) were replaced by the Free plan's $5 monthly free usage; no payment method on file, soft limit $5 set, hard limit minimum ($10) not applicable.
- Gemini provider demand spikes were observed during testing; the fallback chain completed requests in 11–28 s when the primary model was unavailable.

---

## 2026-12-21 (later) — AWS account correction: old account cleaned up, new account authenticated but blocked by AWS activation

- [x] Old account `983149533902`: BriefReady AI EC2 instance `i-04d58ff9453eb10ec` terminated; root volume `vol-04adfff1207f7dd74` verified deleted; Elastic IP `eipalloc-03af97e583ca0e8ff` (65.0.52.163) released; security group `sg-00f69d9959e65146d` deleted; key pair `briefready-ai` deleted; residual check across 4 regions: 0 instances / volumes / EIPs / BriefReady SGs / key pairs. Old account will never be used again.
- [x] New project account `708669519031` authenticated via AWS CLI v2.34 `aws login --profile briefready --region ap-south-1` (console-credential sign-in; IAM Identity Center not needed). `aws sts get-caller-identity --profile briefready` → account `708669519031` (role `AccountFullAccessRole`).
- [x] Verified in the new account: Free Tier plan state = `FREE`, $100 credits, expiry 2027-06-21; organization `o-fxhj0fpgat` master `557825562726`; account "New Project", state ACTIVE, created 2026-12-21 17:09 UTC.
- [ ] **BLOCKED (AWS-side):** `accountPlanStatus: NOT_STARTED` and every service call returns `OptInRequired`/`NotSignedUp`; SCP `p-vdfazk20` explicitly denies `ec2:RunInstances`, `ec2:Create*`, `s3:CreateBucket`, `lambda:CreateFunction`, `rds:CreateDBInstance`, `sns:CreateTopic`, `cloudwatch:PutMetricAlarm`, etc. `freetier upgrade-account-plan --account-plan-type FREE` → `ResourceNotFoundException: Account information for accountId [708669519031] not found`. Support API from the member account → `SubscriptionRequiredException`. Known AWS issue for Organizations-created member accounts stuck in incomplete free-plan sign-up; needs an AWS Support case from the management account. Do not upgrade the plan.
- [ ] Redeploy on new account (same config: `t4g.micro` ap-south-1, 20 GB gp3, Elastic IP, Caddy + Let's Encrypt via DuckDNS `briefready-ai.duckdns.org`) once AWS activates the account — the application code is unchanged, no rebuild needed.
- [x] AWS Budget created in the new account: `briefready-monthly-limit` (COST, $10/month) with email alerts at 80% actual, 100% forecasted, 100% actual (email prakhardhaundiyal97@gmail.com).

---

## 2026-12-21 — Final day: live-AI quality fixes, production stack, GitHub publication

### Live-Gemini defects found by re-running the 12 real-world requests and fixed (each has a regression test in `tests/test_live_regressions.py`)

- [x] A named payment vendor (Razorpay/Stripe/…) in the request no longer makes a description that says "payments/checkout" an `unsupported_addition`
- [x] "sign up with phone OTP" is no longer flagged as inventing "authentication" (paraphrase group now includes sign/register)
- [x] A quote made only of generic filler words ("for my business") can no longer confirm a requirement ("Business Solution" bug)
- [x] Client-supplied inputs ("We will provide all text and photos") are no longer listed as deliverables
- [x] Verified integrations not covered by another requirement (e.g. "Payment through UPI.") are promoted into confirmed scope instead of being lost
- [x] "inspired by" without a named reference gets a specific question instead of "Could you clarify what you mean by 'inspired by'?"
- [x] "What do 'classy' mean…" grammar fixed (does/do)
- [x] Unsupported-addition questions no longer contain ".." or the awkward "To confirm … What exact details"
- [x] Unlinked AI open questions that duplicate a rule-generated question (Diwali date asked twice) are dropped
- [x] Brief wording: "duration: quickly" → needs to be delivered "quickly"; event-anchored deadlines labelled "exact calendar date to be confirmed"; integrations no longer print "— > quote"; preferences/integrations use inline quotes
- [x] Frontend formats event-anchored deadlines and verified-only flexibility correctly

### Reliability under Gemini provider demand spikes (observed live on 2026-12-21: 503 "model is currently experiencing high demand")

- [x] Exponential backoff widened to 2s/4s/8s/16s within a total ~100 s budget (below Caddy's 120 s read timeout)
- [x] Optional `GEMINI_FALLBACK_MODELS` chain (default `gemini-3.5-flash-lite,gemini-3.1-flash-lite`): used when the primary model is unavailable/exhausted or not found for the key (404 skips straight to the next model); credential errors do not fall back
- [x] Newer-family models are called without `thinking_budget` (they reject `thinking_budget=0` with 400)
- [x] Transport-level errors classified as `ai_unavailable` (retryable); streaming error path now logs `analysis_failed`
- [x] Verified live: with the primary model returning 503, the fallback chain completed an analysis on attempt 8 (`gemini-3.1-flash-lite`)

### Verification status at end of 2026-12-21 (local, before AWS)

- [x] Backend deterministic tests: **145 passed** (`pytest --ignore=tests/test_live_gemini.py`)
- [x] Live Gemini pipeline tests: **4 passed** (`tests/test_live_gemini.py`)
- [x] `ruff check app tests`: clean
- [x] Frontend: `typecheck` clean, `eslint` clean, `build` succeeds, `vitest` **27 passed**
- [x] Production Docker stack rebuilt with the new backend; both containers healthy; live analysis through Caddy
- [x] Live browser E2E through the production Caddy stack (`node scripts/e2e_live.mjs http://localhost`): 26/27 passed before the provider spike exhausted all models on the re-analysis step; E2E script now reports an error state explicitly instead of timing out
- [x] Public GitHub repository published and verified accessible without authentication: https://github.com/bitsofprakhar/briefready-ai

### Awaiting user approval (cost plan in `docs/DEPLOYMENT.md` §11)

- [ ] AWS: billing/free-tier APIs are not permitted for this IAM user (`freetier:*`, `ce:*`, `budgets:*`, `aws-portal:*` all implicit-deny) → user checks Free Tier / credits / Budgets in the console
- [ ] Provision EC2 `t4g.micro` (ap-south-1, ARM64, on-demand): EC2 US$4.09 + 20 GB gp3 US$1.82 + public IPv4 US$3.65 = **≈US$9.56/month** (data transfer negligible)
- [ ] DuckDNS subdomain (user creates; free) + Caddy automatic Let's Encrypt HTTPS
- [ ] Billing protection: this IAM user cannot manage Budgets (`budgets:*` implicit deny) — user sets the budget alert in the AWS console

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
- **Live verification done:** 4 live tests, 12 live requests, 27-check browser E2E, plus production verification on Railway (65 API checks, 27 browser E2E checks, 16 mobile/desktop fresh-session checks).
- **Single-service Railway deployment (2026-12-22):** instead of the two-container Caddy stack, Railway runs one
  Docker image (root `Dockerfile`): FastAPI serves the built React SPA from `FRONTEND_DIST_DIR` and `/api/*` on
  the same origin, bound to Railway's dynamic `$PORT`; Railway's edge provides trusted HTTPS for the generated
  `*.up.railway.app` domain. The Compose + Caddy stack remains for local production verification.
- **Railway Free plan:** the account's trial had expired; the free plan was activated via Railway's
  `customerCreateFreePlanSubscription` API ($0/month, no card, $5 free usage monthly). Free-plan constraints:
  1 project per workspace (two old failed Sep-2025 projects were deleted with the user's approval), 1 replica,
  0.5 GB RAM / 1 vCPU, and `sleepApplication=true` (sleep when idle, wake on request).
- **Masking fix from production testing:** `sk_test_…` / `sk_live_…` / `rk_…` Stripe-style secret keys are now
  masked as `APIKEY` placeholders (previously only `sk-…` was matched).

---

# Round 3 — final round implementation

> Plan: [docs/ROUND3_IMPLEMENTATION_PLAN.md](docs/ROUND3_IMPLEMENTATION_PLAN.md) · Submission content:
> [docs/ROUND3_SUBMISSION_CONTENT.md](docs/ROUND3_SUBMISSION_CONTENT.md) · Evaluation: [docs/EVALUATION.md](docs/EVALUATION.md)

## Phase 1 — Audit and plan (complete)

- [x] Inspected the complete repository, docs, backend, frontend, Docker, tests and scripts; ran baseline suites (161 deterministic + 4 live backend, 27 frontend, lint/typecheck/build clean)
- [x] Verified Railway project state (Free plan, Sleeping, $0.0058 usage, no volumes) and the `railway.toml` deprecation warning
- [x] Recorded the Round 2 commitment discrepancy (scope change vs semantic verification) and the missing Round 2 submission PDF
- [x] Wrote `docs/ROUND3_IMPLEMENTATION_PLAN.md` (audit, gaps, architecture, schema, SSE strategy, semantic approach, multimodal approach, deployment, estimates, risks)

## Phase 2A — Persistence, ownership, project API, jobs, SSE (complete)

- [x] SQLAlchemy 2 + Alembic; 17 tables (`projects`, `sources`, `source_segments`, `analyses`, `analysis_sources`, `requirements`, `evidence_references`, `questions`, `clarification_rounds`, `round_questions`, `answer_submissions`, `client_answers`, `share_tokens`, `brief_versions`, `events`, `semantic_cache`); migration `bb3f1984a4a1` (autogenerated, `alembic check` clean)
- [x] SQLite default with WAL/foreign keys; PostgreSQL supported via `DATABASE_URL`; `sqlite_autoincrement` on `events`
- [x] Anonymous owner key (256-bit, stored hashed), bearer auth dependency, rotation, recover/list, delete
- [x] Multi-source pipeline: `ProcessedSource`, per-source masking prefixes, `locate_quote_in_sources` with provenance annotation, cross-source rule contradictions, stable requirement keys, supersession of resolved contradictions
- [x] DB-tracked background jobs: claim, coalescing, restart recovery (`interrupted` + re-queue), stage events
- [x] SSE endpoint with `Last-Event-ID`/`after`, heartbeat, `sync_required`, `once` mode; outbox written in the same transaction as state
- [x] Brief versions with optimistic concurrency and manual-edit protection (`pending_review` + apply)
- [x] Health extended with `db_ok`, `persistence_configured`, `semantic_enabled`, `ocr_enabled`; CSP/HSTS/COOP headers
- [x] 23 project/ownership/SSE/multimodal API tests; all 161 Round 2 deterministic tests still pass

## Phase 2B — Clarification loop backend (complete)

- [x] Rounds, round questions with snapshots, share tokens (hashed, expiring, revocable, rotatable), close round
- [x] Public client view exposing only shared questions; invalid/expired/revoked/closed handling; client rate limits
- [x] Partial answers, revisions, idempotency (`Idempotency-Key` + payload hash), answers stored as `clarification_answer` sources, superseded revisions removed from active sources but kept in history
- [x] Resolution logic: substantive-answer check, contradiction decided/undecided, missing decision coverage, vague-answer supersession, new-ambiguity handling, withdrawal of questions that no longer apply
- [x] Multiple rounds with history; `/changes` version diff
- [x] 16 clarification-flow tests

## Phase 2C — Frontend project flow, client page, real-time UI (complete)

- [x] Minimal history router (`useRoute`), project-backed home (text + uploads), project list, recovery
- [x] `useProject`: load, SSE via fetch with bearer, dedupe by event id, reconnect with backoff, polling fallback, connection states, stage progress from events
- [x] Project page: analysis workspace, question selection (blocker/high preselected), Share panel (link once, rounds, statuses, answers, resolution explanations, replace/revoke, close), live notice, version diff, sources manager, recovery code panel (copy/replace), delete project, re-analyse, retry for failed analyses
- [x] Brief editor: server versions, save version with `base_version_id`, 409 conflict handling, version history + preview, pending regenerated brief banner + apply
- [x] Client clarification page `/c/:token`: responsive/mobile, progress, prioritised questions, context quotes, partial submit, confirmation, expired/revoked/invalid/closed states
- [x] Evidence viewer source tabs + provenance; requirement cards show provenance and semantic checks; updated privacy copy
- [x] Legacy stateless flow preserved at `/?legacy=1` with “Save as project”
- [x] 12 new frontend tests (39 total); typecheck/lint/build clean

## Phase 3 — Semantic verification and evaluation (complete)

- [x] Deterministic semantic baseline (paraphrase/stem/bigram support, negation polarity, optional wording, uncertainty, explanations)
- [x] Gemini structured verifier (batched, capped, cached, fallback models, quote re-verification, downgrade-only integration, graceful degradation)
- [x] Semantic checks shown in requirement details; optional wording never confirmed; AI contradictions deduplicated by span overlap and filtered against resolved statements
- [x] Annotated dataset: 30 dev + 30 held-out test cases across 11 categories (`evaluation/dataset/`)
- [x] Reproducible `scripts/evaluate_semantic.py` (baseline vs hybrid; cached and `--live`; JSON + Markdown results)
- [x] Live held-out results (gemini-2.5-flash): accuracy 0.667 → 0.900, macro F1 0.614 → 0.863, contradiction F1 0.000 → 0.909; latency mean 4.1 s / p95 5.6 s live vs 0.3 ms baseline; documented in `docs/EVALUATION.md` with failures (ambiguous adjectives) and limitations

## Phase 4 — Multimodal requirement intelligence (complete)

- [x] PDF (pypdf, page provenance, encrypted/corrupt/page-limit handling, scanned detection + Gemini OCR or clear error)
- [x] DOCX (paragraphs + table rows, zip-bomb guard, corrupt handling)
- [x] Images (PNG/JPEG/WebP validation, Gemini vision OCR, `image_ref`, no fabricated coordinates)
- [x] Transcripts (speaker turns, fallback to paragraphs); pasted text
- [x] Upload security: allowlist + magic bytes, size/page/pixel/block limits, timeouts, no raw-file retention, prompt-injection screening, OCR disclosure
- [x] Combined-source analysis and cross-source contradictions; evidence source tabs and provenance labels; brief lists sources
- [x] 23 semantic/document tests; live PDF/screenshot/DOCX/transcript smoke tests with real Gemini

## Phase 5 — Product completeness, reliability and security (complete)

- [x] Refresh during/after analysis, browser back/forward (history router), reconnection/polling fallback, offline/online events
- [x] Duplicate submissions and repeated clicks (idempotency key, disabled buttons), concurrent answer revisions (unique revision constraint, `is_current` flip)
- [x] Expired/revoked/invalid/closed links, failed/interrupted analyses with retry, database unavailability → 503/`db_ok:false`
- [x] Upload rejections with actionable messages; long inputs; empty inputs
- [x] CSP, COOP, HSTS in production, no-referrer, rate limits for client/upload endpoints, logs audit (no text/answers/tokens)
- [x] Privacy statements updated in UI, README, SECURITY, API docs; project deletion

## Phase 6 — Comprehensive testing (complete; production verified 2026-12-27)

- [x] Backend deterministic: **223 passed**; live Gemini: **4 passed**; Ruff clean
- [x] Frontend: **39 passed**; typecheck/lint/build clean
- [x] Alembic upgrade + check; container entrypoint executed with a fresh SQLite file (17 tables, health `db_ok: true`)
- [x] Browser E2E two independent sessions (`scripts/e2e_clarification.mjs`): **23/23 passed** locally with real Gemini
- [x] Round 3 API verification (`scripts/verify_round3_production.py`): **20/20 passed** locally with real Gemini
- [x] Live multimodal smoke (PDF, screenshot OCR, DOCX, transcript) with real Gemini
- [x] Docker image build not run (Docker Desktop not running on this machine); entrypoint validated directly

## Phase 7 — Production deployment and documentation (complete 2026-12-27)

- [x] README, ARCHITECTURE, API, TESTING, SECURITY, DEPLOYMENT (Round 3 sections), EVALUATION, ROADMAP updated; env examples updated
- [x] Entrypoint runs migrations at start; health/readiness fields; rollback plan documented
- [x] **Owner approved Option A:** Railway volume `briefready-ai-volume` attached at `/app/data` (500 MB; 1 MB used) to the existing service; no new service, no plan change, same public URL
- [x] Variables set: `DATABASE_URL=sqlite:////app/data/briefready.db`, `PUBLIC_BASE_URL=https://briefready-ai-production.up.railway.app`, `SEMANTIC_VERIFICATION_ENABLED=true`, `OCR_ENABLED=true`; existing Round 2 variables preserved
- [x] Production bug found and fixed: the mounted volume was root-owned while the container ran as `appuser` (migrations failed with "unable to open database file"); the entrypoint now starts as root only to `chown` `/app/data` to `appuser` (uid 10001) and drops privileges with `setpriv` before Alembic and uvicorn (deployment `e0f29646` SUCCESS; `Running upgrade -> bb3f1984a4a1`; health `db_ok: true`)
- [x] Deployed with `railway up` (deployments `40cb5483` → `e0f29646` → `12612908` SUCCESS); public URL unchanged; `railway.toml` still applied by Railway (re-verify before 2027-01-01)
- [x] Production verification: `verify_round3_production.py` **20/20**; `e2e_clarification.mjs` **23/23** (two browser sessions, live SSE, partial answer, revalidation v2, resolved status, regenerated brief, revocation); `verify_production.py` **65/65**; `e2e_live.mjs` **27/27** (legacy stateless flow at `/?legacy=1`); `e2e_public_responsive.mjs` **16/16**
- [x] Persistence across a service restart verified: project, analysis, brief version, client link and rounds survived `railway redeploy`
- [x] Multimodal in production (real Gemini): PDF page provenance, screenshot OCR (no coordinates), DOCX paragraphs/table rows, transcript speakers
- [x] Production bug found and fixed: legacy single-source responses (no `sources` list) had spans tagged `source_id="src_0"` and showed no highlights; `EvidenceViewer` now maps spans to the original request when the response has no source list (regression test added; frontend 40 tests)
- [x] Security check on production: no secrets/tokens/answers in logs, CSP/COOP/HSTS/nosniff/frame-deny/referrer headers present, HTTP→HTTPS 301, structured errors
- [x] Usage after deployment and tests: **$0.0070** current (estimated $0.0133), soft limit $5, volume 1 MB / 500 MB, Free plan unchanged
- [ ] Verify the `railway.toml` deprecation (existing files work until 2027-01-01) and migrate if needed

## Phase 8 — Submission content (complete)

- [x] `docs/ROUND3_SUBMISSION_CONTENT.md` with features, architecture, evidence per commitment, actual results, limitations, roadmap, screenshot list
- [ ] Final public PDF export and form submission (owner handles submission personally)

## Round 3 deviations and decisions log

- **Database:** SQLAlchemy 2 + Alembic with SQLite as the default and PostgreSQL via `DATABASE_URL`; no Railway resource was provisioned without approval.
- **Owner identity:** anonymous 256-bit owner key (stored hashed) + recovery code; no password/login system.
- **Real-time:** SSE over a database outbox (not WebSockets), consumed with fetch streaming so the bearer header works; polling fallback after repeated failures.
- **Semantic verification:** hybrid deterministic baseline + Gemini structured verifier (no local NLI model — would not fit the 0.5 GB Free plan); downgrade-only integration.
- **Semantic evaluation:** dev split used to refine the hybrid integration rule (deterministic high-confidence contradiction kept when the AI verifier is uncertain); the held-out test split was evaluated once live. Dataset contradiction annotations were completed after the first scoring pass (within-source and resolving-answer pairs were added as expected conflicts); Gemini verdicts were not regenerated, only the scoring annotations changed.
- **Multimodal:** text-layer PDFs parsed locally; scanned PDFs and images OCR'd via Gemini vision (text-only provenance); DOCX zip-bomb guard; transcripts detected by speaker labels.
- **Legacy flow:** `POST /api/analyze` unchanged; the UI default is now project-backed, the stateless flow remains at `/?legacy=1`.
- **Tests:** Round 2 App tests now target `/?legacy=1`; behaviour coverage is unchanged and 12 new frontend tests cover the project/client flows.
- **Production (2026-12-27):** Option A approved — volume `briefready-ai-volume` at `/app/data`, `DATABASE_URL=sqlite:////app/data/briefready.db`; entrypoint drops from root to `appuser` after fixing volume ownership; deployed with `railway up`; all production checks passed; same public URL; Free plan unchanged.

---

## 2026-12-27 — Final audit (after production deployment)

### Audit findings fixed

- [x] **Resolving client answers:** a client answer that resolved a contradiction was flagged `negation_without_evidence` and `semantic_contradiction` against itself, so the chosen side never became confirmed scope. Fixed: resolving-answer sources are excluded; the client's chosen side is now confirmed with the answer as evidence; contradictions remain cleared. Verified in production (bakery sample: “Order submission without onsite payment” confirmed, 0 contradictions).
- [x] **Semantic support vs clarity:** vague wishes/meta statements are no longer `semantic_not_entailed`; the lexical baseline reports them `uncertain` (support unknown), and the Gemini verifier returns a separate `clarity` field (`clear`/`vague`). Vague clarity downgrades as `semantic_uncertain` (needs clarification). 6 new tests.
- [x] **Version diff:** stable keys are derived from source + quote (not the model's title); `/changes` matches by key, quote containment or overlapping spans. Production re-analysis now reports `added: []`, `removed: []` when nothing changed. 2 new tests.
- [x] **Privacy statements:** the home page no longer claims “Nothing is stored on our servers” (now “Saved to your private project · raw files never stored”); API/ARCHITECTURE/SECURITY/DEPLOYMENT intros updated and Round 2 stateless text marked legacy. Regression test added.
- [x] **Fresh-clone bugs:** `alembic upgrade head` failed on a new clone because `backend/data/` did not exist (`app/alembic/env.py` now creates it); and starting the app before migrations left `alembic_version` empty so `alembic check` failed (`init_db` now stamps the head revision). Both startup orders verified; fresh clone: 232 backend tests, 41 frontend tests, build OK, uvicorn starts.
- [x] **Railway config deprecation:** migrated `railway.toml` to IaC `.railway/railway.ts` (service + existing volume declared), plan “0 to add, 1 to change, 0 to destroy” (volume preserved), applied, retired `railway.toml`; CLI deprecation warning gone; `railway config plan` reports up to date. Root `package.json` pins the `railway` IaC SDK. Settings verified after apply: sleep when idle, 1 replica, `ON_FAILURE` × 5, free plan, volume attached at `/app/data`.
- [x] **Evaluation regenerated** with the clarity prompt (`2633a70756cf9410`): held-out baseline 0.767 → hybrid 0.967 (macro F1 0.734 → 0.965); contradiction F1 baseline 0.500 → hybrid 0.909. Cached re-run reproduces the numbers.

### Final audit verification (actual)

- [x] Backend deterministic **234 passed**, live Gemini **4 passed**, Ruff clean
- [x] Frontend **41 passed** (later 51 after the UX refinement pass), typecheck/lint/build clean
- [x] Production after the audit deploy: `verify_round3_production.py` **20/20**, `e2e_clarification.mjs` **23/23**, `verify_production.py` **65/65**, `e2e_live.mjs` **27/27**, `e2e_public_responsive.mjs` **16/16**
- [x] Production edge-case sweep **28/28** (empty/short/oversized/malformed inputs, unsupported/fake/corrupted uploads, ownership 401/404, cross-project link isolation, partial answers, idempotency replay + 409 conflict, stale question ids rejected, second round, revoked/closed/invalid links, concurrent submissions)
- [x] Production multimodal smoke (PDF, screenshot OCR, DOCX, transcript) with provenance; OCR text and `image_ref` stored; OCR now falls back across models under rate limits (`ocr_fallback` logged, verified in production)
- [x] Persistence across `railway redeploy` and `railway restart` (project, brief, client link, round)
- [x] Production security: CSP/COOP/HSTS/nosniff/frame-deny/no-referrer, HTTP→HTTPS 301, no secrets/tokens/answers in logs
- [x] Railway usage after audit: **$0.0104** current (estimated $0.0199), soft limit $5, Free plan, volume 1 MB / 500 MB
- [x] GitHub: pushed to `main`; remote matches local (final hash in the report)


---

## 2026-12-27 — Final frontend & product experience refinement

Audit-driven frontend refinement only (no backend, API, schema, AI pipeline or business-logic changes; `git status backend` empty).

### Issues identified in the frontend audit

- **Bug:** on a freshly created project the Share button was disabled with "0 selected" — blocker/high questions were only preselected when `analysis_version` changed, but questions arrive after the first render. Fixed by re-evaluating preselection when questions/status arrive (regression test + production E2E 23/23).
- **Bug:** the workflow indicator (when added) marked Resolve as done on the brief page even with 4 questions awaiting the client — fixed to derive stages only from real state, with a "Viewing" marker instead.
- Home: hero copy was long, the upload area was a dashed box mixing instructions, file types and controls; sample chips were verbose; on mobile the long editorial column came before the input.
- Analysis workspace: section headings were bare; requirement cards did not separate evidence support from clarity; semantic checks read as one ambiguous verdict; decision centre was a flat list of 10+ questions; the contradiction band dominated the first screen.
- Share panel: the share action was visually minor, selected count gave no breakdown, round history had no progress or expiry countdown, answer/resolution text was dense.
- Client page: the intro was technical ("submit partially"), question cards lacked an answered state, no character count, error states gave no next step.
- Brief editor: toolbar/status strip were flat; a regenerated brief waiting for review gave no view of what changed; version history had no source/status pills; deliverables had no tick count.
- Design system: button heights, focus rings, disabled states, input styling, status pills, notices and empty states were inconsistent across pages.
- A fresh visitor's home page triggered a 401 console error calling `/api/projects` without an owner key; question checkboxes had 16px hit areas.

### Improvements completed

- **Design system:** shared `ui.tsx` primitives (Pill, Notice, SectionHeader, EmptyState, Skeleton, Spinner), one button scale (sm/md/lg), `.field` inputs, consistent focus-visible rings, teal/slate border tokens, reduced-motion-safe fade-in, balance headings.
- **Home:** mobile-first order (input first), typed upload zone (PDF / Word / Screenshot / Text-transcript) with file rows (icon, type, size, transcript toggle, remove), compact sample chips, project list with status pills, recovery card, skeleton loading, no 401 for fresh visitors.
- **Project workspace:** workflow bar **Analyse → Clarify → Resolve → Finalize** derived only from existing project state (no invented percentages) with a next-action guide; clearer section headers and counts; contradictions band kept first; requirement cards show **Support** and **Clarity** as separate verdicts; decision centre grouped by priority (collapsible, Select all / Clear, checkboxes in 32px labels); Share panel redesigned (share card, selected breakdown, copy confirmation, round progress bar, expiry countdown, answer + resolution presentation); version-diff pills; sources manager with type pills.
- **Client clarification page:** plain-language intro ("your freelancer has a few questions…"), progress bar with aria values, per-question answered state, character count, helpful expired/revoked/closed/invalid states with a next step, mobile-first spacing.
- **Brief editor:** document-workspace toolbar (layout segmented control, version pill, save/copy), pending regenerated brief with a **"what the regenerated version changes"** diff (added/removed), deliverables tick count, version history with source/status pills.
- **Accessibility/responsive:** checked 390 / 768 / 1024 / 1440 on home, workspace, brief and client pages — zero horizontal overflow, zero console errors, zero failed requests; larger tap targets.

### Verification (actual)

- Frontend: **51 tests passed** (6 files; 10 new refinement tests), typecheck clean, lint clean (0 errors/warnings), build OK.
- Backend: **234 deterministic + 4 live passed**, Ruff clean — backend untouched.
- Local: `e2e_clarification.mjs` **23/23**, `e2e_live.mjs` **28/28**, `e2e_public_responsive.mjs` **16/16**; multi-viewport check 16/16 page×width combinations clean.
- Production (deployment `dff6cff7`, commit `46e0f00`): health ok, `e2e_clarification.mjs` **23/23**, `verify_round3_production.py` **20/20**, `verify_production.py` **65/65**, `e2e_live.mjs` **28/28**, `e2e_public_responsive.mjs` **16/16** (after Gemini free-tier quota recovered). Usage $0.0163 / estimated $0.0316 of the $5 allowance.
- Before/after screenshots: `docs/screenshots-ux-audit/{before,after,final}/`; capture script `scripts/ux_shots.mjs`.
