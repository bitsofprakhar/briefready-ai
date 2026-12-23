# BriefReady AI

> **Build what clients mean, not what developers assume.**
> AI proposes. Code verifies.

**Team OneCoder** · CodeWarriors India — Round 2

**Live app (HTTPS, no login):** <https://briefready-ai-production.up.railway.app>
**Repository:** <https://github.com/bitsofprakhar/briefready-ai>

BriefReady AI turns vague, incomplete or contradictory client messages into evidence-backed project briefs.
Paste an unstructured request; the product extracts requirements **with exact source quotes**, verifies every
quote and interpretation in deterministic Python, detects ambiguities, contradictions and missing decisions,
ranks the questions you must ask, and produces an editable brief you can copy and send.

No login. No database. No stored client requests. Stateless by design.

---

## The problem

Freelancers and software teams receive requests like:

> *"I need a modern website for my bakery. It should look premium. Budget around 50k, need it quickly.
> I want online payments also, but customers should not be able to pay through the website."*

Read literally, this request contains vague goals, a missing timeline, an approximate budget and a direct
contradiction. Teams that skim it assume the wrong scope, under-quote, and discover the mismatch during delivery.

## The solution

A four-layer pipeline where **the AI only proposes and deterministic code decides what becomes confirmed scope**:

1. **Input processing** — size checks, normalisation, masking of emails / phone numbers / credentials before
   any text leaves the server, prompt-injection screening.
2. **AI extraction (Google Gemini, structured JSON)** — proposes requirements, deliverables, budget, timeline,
   integrations, exclusions, ambiguities and contradictions, each with a verbatim source quote.
3. **Python validation engine** — verifies every quote against the original request (exact character positions),
   checks numbers, negations and unsupported additions, flags vague wording, detects rule-based conflicts, and
   classifies every requirement as **Confirmed** or **Needs clarification**. Unsupported claims can never enter
   confirmed scope.
4. **Requirement intelligence** — compares validated requirements with a JSON template for the project type
   (business website, e-commerce, mobile app, SaaS, AI application, general software) to surface **Missing
   decisions**, then ranks deduplicated **Clarification questions** (Blocker / High / Medium) and builds a
   **structured brief** whose deliverables come only from confirmed scope.

---

## Screenshots

Captured from the running app with the **real Gemini API** (`docs/screenshots-live/`); the earlier
`docs/screenshots/` set was captured with a controlled extraction fixture before a key was available.

| Screen 1 — Request workspace | Screen 2 — Analysis workspace (live Gemini) |
| --- | --- |
| ![Request workspace](docs/screenshots-live/01-request-workspace.png) | ![Analysis workspace](docs/screenshots-live/04-analysis-workspace.png) |

| Evidence-linked selection | Decision centre |
| --- | --- |
| ![Evidence linked](docs/screenshots-live/05-evidence-linked.png) | ![Decision centre](docs/screenshots-live/07-decision-centre.png) |

| Classification details | Screen 3 — Brief editor |
| --- | --- |
| ![Classification details](docs/screenshots-live/06-classification-details.png) | ![Brief editor](docs/screenshots-live/08-brief-editor.png) |

> **Live verification:** all four live Gemini tests pass, 12 real-world client requests were run through the real
> pipeline (14 bugs found and fixed), and a 27-check browser end-to-end run (`scripts/e2e_live.mjs`) passed against
> the live stack. The same suites were re-run against the **public Railway deployment**
> (<https://briefready-ai-production.up.railway.app>): **65/65** production API checks (`scripts/verify_production.py`,
> 5 real-world requests), **27/27** browser E2E checks, and **16/16** mobile/desktop fresh-session checks
> (`scripts/e2e_public_responsive.mjs`). Details: [docs/TESTING.md](docs/TESTING.md).

---

## Architecture

Production runs on **Railway** as a single service: one container serves the FastAPI API and the built React
SPA on the same origin, behind Railway's HTTPS edge.

```
Public user
    │  HTTPS
    ▼
Railway edge (*.up.railway.app, trusted TLS) ── HTTP → container :$PORT (dynamic PORT)
    ▼
Single Docker container (root Dockerfile, multi-stage)
    ├─ React production bundle  (/assets hashed + immutable, index.html SPA fallback)
    └─ FastAPI (/api/*)
         ├─ 1. input_processor      validate · normalise · mask PII · injection screen
         ├─ 2. ai_extractor         Google Gemini · structured JSON · retries/backoff/timeouts
         ├─ 3. validation_engine    evidence positions · numbers · negations · vague terms · contradictions
         ├─ 4. intelligence_engine  project templates → missing decisions + optional recommendations
         ├─ 5. question_engine      linked · deduplicated · Blocker / High / Medium
         └─ 6. brief_generator      Markdown brief + deliverables from confirmed scope only
    │
    ▼
Gemini API (egress only — GEMINI_API_KEY is a backend-only service variable, never in the browser)
```

Each stage is a separate module; nothing is implemented inside one endpoint or one prompt.
For local production verification, the two-container Compose + Caddy stack (`backend/Dockerfile`,
`frontend/Dockerfile`, `docker-compose.yml`, `deployment/Caddyfile`) is still available.
Full detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Technology stack

| Layer | Stack |
| --- | --- |
| Frontend | React 18, TypeScript, Vite 6, Tailwind CSS 3, Lucide React, Framer Motion, react-markdown |
| Backend | Python 3.12, FastAPI, Pydantic v2, official `google-genai` SDK, Pytest, Ruff |
| Intelligence | Gemini structured extraction, deterministic validation rules, JSON project templates, question ranking |
| Deployment | Railway (single Docker service, dynamic `PORT`, `/api/health` healthcheck, Southeast Asia region, HTTPS `*.up.railway.app` domain) |
| Local alternative | Docker Compose + Caddy 2 (automatic HTTPS) |

---

## Features

- **No registration** — a judge or visitor can complete the whole workflow immediately.
- **Evidence-first workspace** — the original request is shown with real highlights positioned from backend
  character offsets. Selecting a requirement highlights its evidence; clicking a highlight selects the requirement.
  Missing decisions are never highlighted because there is nothing to highlight.
- **Three separate classification sections** — Confirmed scope, Needs clarification, Missing decisions.
- **Expandable reasoning** — every requirement explains its evidence match, classification reasons, AI proposal
  vs. final decision, constraints and validation flags.
- **Contradictions** — rule-based conflict detection (e.g. online payments requested *and* website payments ruled
  out) with both statements quoted, plus verification of AI-proposed conflicts.
- **Decision centre** — prioritised, specific, deduplicated questions with "why it matters", linked to the
  requirement or decision they resolve, and a one-click **Copy questions**.
- **Final brief editor** — Markdown source + live document preview, editable title and content, interactive
  deliverables checklist, pending decisions, open questions, **Copy brief** (always the latest edited version)
  and local draft restore.
- **Honest loading state** — each of the six stages is marked complete only when the backend reports it finished
  (NDJSON stream). No simulated progress.
- **Actionable errors** — empty/short/oversized input, network, rate limit, AI timeout/unavailability, invalid AI
  response; the input is preserved and retry is offered.
- **Privacy** — common sensitive details are masked before the AI call and restored only for evidence matching;
  no raw request text is logged; nothing is persisted server-side.

---

## Local development

### Prerequisites

- Python 3.11+ (tested on 3.12), Node.js 20+ (tested on 22/26), npm
- A Google Gemini API key ([Google AI Studio](https://aistudio.google.com/apikey))

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows (PowerShell / Git Bash)
.venv/Scripts/python -m pip install -r requirements-dev.txt
# macOS / Linux
# .venv/bin/python -m pip install -r requirements-dev.txt

cp .env.example .env        # then set GEMINI_API_KEY=...
.venv/Scripts/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API: <http://127.0.0.1:8000/api/health> · interactive docs: <http://127.0.0.1:8000/api/docs>

### 2. Frontend

```bash
cd frontend
npm install
npm run dev                 # http://localhost:5173 — proxies /api to 127.0.0.1:8000
```

Or start both together: `bash scripts/dev.sh` (Git Bash / macOS / Linux) or `powershell -File scripts/dev.ps1`.

### 3. Tests and lint

```bash
cd backend && .venv/Scripts/python -m pytest      # 165 tests incl. 4 live Gemini (skipped automatically if no key)
cd backend && .venv/Scripts/python -m ruff check app tests
cd frontend && npm test                           # 27 Vitest tests
cd frontend && npm run typecheck && npm run lint && npm run build
```

### Environment variables

| Variable | Where | Default | Purpose |
| --- | --- | --- | --- |
| `GEMINI_API_KEY` | backend only | — | **Required.** Google Gemini API key. Never exposed to the browser. |
| `GEMINI_MODEL` | backend | `gemini-2.5-flash` | Configurable Gemini model name. |
| `MAX_INPUT_CHARS` | backend | `12000` | Hard limit on request length (413 above it). |
| `MIN_INPUT_CHARS` | backend | `20` | Minimum request length (422 below it). |
| `GEMINI_TIMEOUT_SECONDS` | backend | `45` | Per-call timeout. |
| `GEMINI_MAX_RETRIES` | backend | `2` | Retries for rate limit / 5xx / timeout / malformed JSON (exponential backoff). |
| `GEMINI_THINKING_BUDGET` | backend | `0` | `0` = no model thinking (fastest); `-1` automatic; or a token budget such as `1024`. |
| `RATE_LIMIT_PER_MINUTE` | backend | `10` | Per-IP limit on `/api/analyze` (in-memory). |
| `CORS_ORIGINS` | backend | empty | Comma-separated origins. Empty = same-origin only (production). |
| `APP_ENV` | backend | `development` | `production` in deployment. |
| `FRONTEND_DIST_DIR` | backend | empty | Optional path to the built React bundle. Set to `/app/frontend_dist` in the Railway image so FastAPI serves the SPA + API on one origin. Empty in local dev / Caddy compose stack. |
| `SITE_ADDRESS` | compose only | `http://localhost` | Caddy site address in the local Compose stack. Not used on Railway. |
| `VITE_API_BASE_URL` | frontend build | empty | Leave empty: the SPA and `/api` share one origin. |

See `.env.example`, `backend/.env.example`, `frontend/.env.example` and `.env.production.example`.

---

## API

### `GET /api/health`

```json
{ "status": "ok", "service": "briefready-ai", "version": "2.0.0", "ai_configured": true,
  "model": "gemini-2.5-flash", "max_input_chars": 12000, "rate_limit_per_minute": 10 }
```

`status` is `degraded` when `GEMINI_API_KEY` is not configured.

### `POST /api/analyze`

Request: `{ "text": "unstructured client request" }`

Returns `200` with an `AnalysisResponse`:

| Field | Meaning |
| --- | --- |
| `request_id`, `original_request` | Opaque id and the untouched input text |
| `project` | Title, objective, project type + template used |
| `confirmed_requirements[]` | Final = `confirmed`; each has `source_quote`, `quote_status`, `evidence[{start,end,text}]`, `classification_reasons`, `review_flags` |
| `unclear_requirements[]` | Final = `unclear` (vague, contradictory, inferred, unsupported, fabricated quote) |
| `missing_decisions[]` | Template + validation gaps with `priority`, `why_it_matters`, `suggested_question` |
| `contradictions[]` | Conflicting statements with both quotes and evidence spans |
| `exclusions[]`, `design_preferences[]`, `integrations[]`, `constraints[]` | Verified extras |
| `budget`, `timeline` | Verified figures/dates with review notes |
| `deliverables[]` | Built **only** from confirmed scope |
| `recommendations[]` | Optional template suggestions — explicitly not in scope |
| `questions[]` | Ranked `blocker` / `high` / `medium`, linked to requirements/decisions |
| `brief` | `{ title, markdown }` generated from validated data |
| `validation_warnings[]` | What the checks rejected or adjusted |
| `stages[]` | Real completion reports for the six stages |
| `input_stats`, `extraction_meta` | Character/word counts, masked counts, injection signals, model/attempts |

**Streaming progress:** send `Accept: application/x-ndjson` to receive newline-delimited JSON:
`{"type":"stage","stage":{...}}` emitted after each stage truly completes, then `{"type":"result","data":{...}}`
or `{"type":"error","error":{...}}`. Plain JSON is returned otherwise.

**Errors** are structured: `{"error": {"code","message","retryable","details"}}`

| Status | Code | When |
| --- | --- | --- |
| 422 | `invalid_input` | Empty, whitespace-only, too short, or malformed body |
| 413 | `input_too_large` | Over `MAX_INPUT_CHARS` |
| 429 | `rate_limited` / `ai_rate_limited` | Per-IP limit (`Retry-After`) / Gemini quota |
| 502 | `ai_extraction_failed` / `ai_invalid_response` | Gemini failure / unreadable structured output |
| 503 | `ai_not_configured` / `ai_unavailable` | Missing key / Gemini outage |
| 504 | `ai_timeout` | Gemini timeout after retries |
| 500 | `internal_error` | Unexpected error (no internals leaked) |

Interactive docs: `/api/docs`. More: [docs/API.md](docs/API.md).

---

## Production deployment (Railway)

**Live:** <https://briefready-ai-production.up.railway.app>

- **Single service:** the root `Dockerfile` builds the React bundle (Node stage) and runs FastAPI serving both
  the SPA and `/api/*` on Railway's dynamic `$PORT` (8080), as a non-root user. No Caddy, no database, no volumes.
- **Health check:** `GET /api/health` (configured in `railway.toml` and on the service).
- **Environment:** `GEMINI_API_KEY` (secret, service variable only), `GEMINI_MODEL=gemini-2.5-flash`,
  `GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-3.1-flash-lite`, `APP_ENV=production`,
  `FRONTEND_DIST_DIR=/app/frontend_dist`, `RATE_LIMIT_PER_MINUTE=10` (full table in
  [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).
- **Region:** Southeast Asia (Singapore). **Plan:** Railway Free — $0/month, $5 free usage monthly, no card.
- **Redeploy:** `railway up --detach` from the repo root (CLI linked to project `briefready-ai`), or connect the
  GitHub repo with `railway service source connect --repo bitsofprakhar/briefready-ai --branch main --service briefready-ai`.

Full Railway runbook (architecture, variables, verification, spending controls, costs, stopping the deployment,
troubleshooting): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Local production stack (alternative)

```bash
cp .env.production.example .env     # set GEMINI_API_KEY
docker compose up -d --build
docker compose ps                   # both containers should be "healthy"
curl http://localhost/api/health
```

- `backend` — FastAPI/uvicorn, non-root user, **port 8000 not published** (internal network only).
- `web` — multi-stage build: Node builds the React bundle, Caddy serves it and reverse-proxies `/api/*` to
  `backend:8000`. With `SITE_ADDRESS=your.domain.com`, Caddy obtains and renews Let's Encrypt certificates.

---

## Testing

| Suite | Result (this build) |
| --- | --- |
| Backend `pytest` (deterministic) | **161 passed** (`pytest --ignore=tests/test_live_gemini.py`) |
| Backend live Gemini tests | **4 passed** (`tests/test_live_gemini.py`, run with a real key) |
| Backend `ruff check` | clean |
| Frontend `vitest` | **27 passed** (4 files) |
| Frontend `tsc -b` / `eslint` / `vite build` | clean / clean / built |
| Production API checks (`scripts/verify_production.py`) | **65/65 passed** against the public Railway URL |
| Production browser E2E (`scripts/e2e_live.mjs`) | **27/27 passed** against the public Railway URL |
| Production mobile + desktop fresh sessions (`scripts/e2e_public_responsive.mjs`) | **16/16 passed** against the public Railway URL |

Live verification: **4/4 live Gemini tests passed**, **12 real-world requests** were run against `gemini-2.5-flash`
(14 bugs found and fixed from the live run, plus the duplicate-contradiction fix, 28 regression tests in `tests/test_live_regressions.py`), and a **27-check live
browser E2E** (`scripts/e2e_live.mjs`) passed. The backend suite includes **24 diverse realistic requests** (bakery, gym, portfolio, e-commerce, mobile app, AI
chatbot, SaaS, vague, detailed, contradictions, exclusions, sensitive information, multiple budgets, exact
deadlines, prompt injection, fabricated quotes, unsupported interpretations, general software) and controlled
fixtures for fabricated quotes, unsupported interpretations, vague deadlines, irrelevant template requirements,
duplicate questions and invalid Gemini output. Details and honest gaps: [docs/TESTING.md](docs/TESTING.md).

---

## Known limitations (stated honestly)

- **Masking is best-effort regex.** It catches emails, phone-like numbers, common credential patterns and API key
  formats, but not names, addresses in prose or arbitrary secrets. Masked text goes to Google Gemini; masked
  values are restored only for evidence matching and never logged.
- **Validation is rule-based, not a theorem prover.** It checks exact/normalised quotes, numbers, negation words,
  a curated vague-term lexicon and a fixed set of contradiction patterns. It does not claim comprehensive
  semantic understanding; subtle conflicts or unusual phrasing can be missed. Requirements are never silently
  confirmed on weak evidence, but a clear-sounding wrong interpretation may still need human review.
- **Extraction quality depends on Gemini.** The model only proposes; the pipeline can reject or downgrade its
  output, but cannot invent missing requirements. Free-tier quotas apply.
- **Rate limiting is in-memory, per process** — resets on restart; fine for a single-instance MVP.
- **No persistence** — reloading loses the analysis on screen (an edited brief draft is kept in browser
  `localStorage` only). This is intentional for the MVP.
- **Project-type selection** is the AI proposal corrected by keyword signals; a request spanning several types
  (e.g. website + booking system) uses the closest template.
- **Hosting is on Railway's Free plan:** the service sleeps when idle and wakes on the next request (a few
  seconds cold start). Single replica, 0.5 GB RAM / 1 vCPU; rate limiting is per process.
- **Extraction latency depends on Gemini availability:** during provider demand spikes the automatic fallback
  model chain may take 10–40 s per request; occasional `503 ai_unavailable` is possible if all models are down.

## MVP scope — intentionally not built

Login, registration, profiles, subscriptions, payments, database, persistent history, team collaboration,
multimodal uploads, agents, unrelated integrations. Also deferred to Round 3: automatic clarification re-analysis,
multimodal requirement intelligence and scope-change comparison. See [docs/SUBMISSION.md](docs/SUBMISSION.md).

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — modules, data flow, validation rules, templates, design decisions
- [docs/API.md](docs/API.md) — request/response reference, streaming, error codes
- [docs/TESTING.md](docs/TESTING.md) — test inventory, corpus, actual results, gaps
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Railway production runbook (single-service architecture, variables, verification, costs, stopping) + local Docker Compose stack
- [docs/SECURITY.md](docs/SECURITY.md) — security controls and honest limitations
- [docs/SUBMISSION.md](docs/SUBMISSION.md) — Round 2 submission summary and Round 1 → Round 2 changes
- [docs/SUBMISSION_PDF_CONTENT.md](docs/SUBMISSION_PDF_CONTENT.md) — content for the Round 2 submission PDF
- [ROADMAP.md](ROADMAP.md) — phase-by-phase implementation checklist and deviations log

## License

Hackathon project — Team OneCoder, CodeWarriors India Round 2.
