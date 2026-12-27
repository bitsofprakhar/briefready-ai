# BriefReady AI

> **Build what clients mean, not what developers assume.**
> AI proposes. Code verifies.

**Team OneCoder** · CodeWarriors India — Round 3 (final round)

**Live app (HTTPS, no login):** <https://briefready-ai-production.up.railway.app>
**Repository:** <https://github.com/bitsofprakhar/briefready-ai>

BriefReady AI turns vague, incomplete or contradictory client communication into an evidence-backed,
structured project brief — then closes the loop with the client. Paste a request, upload documents,
screenshots or a transcript, share a secure clarification link, and watch client answers become new
evidence that revalidates the requirements and regenerates the brief.

No account. Projects are tied to an anonymous owner key kept in your browser, with a recovery code
for other devices. Nothing is ever confirmed without an exact verified quote.

---

## What's new in Round 3

| Committed improvement | What was built |
| --- | --- |
| **1. Real-time client clarification & brief regeneration** | Persistent projects (SQLite/PostgreSQL via SQLAlchemy + Alembic), secure revocable/expiring client links, a no-login client clarification page, partial answers and multiple rounds, question lifecycle (`pending → shared → answered → under_review → resolved / needs_further_clarification`), live dashboard updates over SSE (database outbox, reconnect, polling fallback), answers stored as new evidence sources, revalidation that can only resolve questions when the answer genuinely addresses them, and versioned briefs where manual edits are never silently overwritten. |
| **2. Semantic verification & measurable accuracy** | A deterministic semantic baseline (paraphrase/stem/bigram support, negation polarity, optional/tentative wording, uncertainty) plus a structured Gemini verifier with quote re-verification, candidate caps, caching and graceful degradation. Semantic verdicts can only downgrade or flag — never confirm. An annotated 60-case evaluation (30 dev + 30 held-out test) with a reproducible script; on the held-out split, relation accuracy rises from **66.7% → 90.0%** and contradiction detection F1 from **0.00 → 0.91** (details in [docs/EVALUATION.md](docs/EVALUATION.md)). |
| **3. Multimodal requirement intelligence** | PDF (page provenance, scanned-PDF detection + OCR fallback), DOCX (paragraphs and table rows), screenshots/images (Gemini OCR, text-only provenance, no fabricated coordinates), meeting transcripts (speaker turns). Upload security (allowlist, magic bytes, size/page/pixel/zip-bomb limits, timeouts, no raw-file retention, prompt-injection screening). Combined-source analysis with cross-source contradiction detection. |

Everything from Round 2 is preserved: the stateless `POST /api/analyze` endpoint (also reachable in
the UI at `/?legacy=1`), the six-stage pipeline, exact-offset evidence verification, templates,
prioritised questions, the editable brief and the editorial design.

---

## The problem

Freelancers and software teams receive requests like:

> *"I need a modern website for my bakery. It should look premium. Budget around 50k, need it quickly.
> I want online payments also, but customers should not be able to pay through the website."*

Read literally, this request contains vague goals, a missing timeline, an approximate budget and a direct
contradiction. Teams that skim it assume the wrong scope, under-quote, and discover the mismatch during delivery.

## The solution — and the Round 3 workflow

1. **Capture sources.** Paste the client message and/or add PDFs, DOCX files, screenshots or a transcript.
   Each source is validated, masked for common sensitive patterns, and split into segments with exact offsets
   (pages, paragraphs, table rows, speaker turns).
2. **AI extraction (Google Gemini, structured JSON).** The model proposes requirements, deliverables, budget,
   timeline, integrations, exclusions, ambiguities and contradictions — each with a verbatim quote and source id.
3. **Deterministic validation + semantic verification.** Every quote is located in its named source; numbers,
   negations, unsupported additions, vague wording, rule contradictions and cross-source conflicts are checked.
   The semantic layer (rules + Gemini) adds meaning-level checks that can only downgrade or flag.
4. **Requirement intelligence.** Project-type templates surface missing decisions; prioritised, deduplicated
   questions are produced (Blocker / High / Medium).
5. **Share with the client.** Tick the questions to ask, create a round, copy the secure link (shown once; only a
   hash is stored). The client answers on any device without an account. Answers arrive in the dashboard
   automatically over SSE.
6. **Revalidate and regenerate.** Client answers become new evidence sources. The pipeline runs again, resolves
   only what the answer actually addresses, keeps unrelated confirmed scope, flags new conflicts, and creates a
   new brief version. If you edited the brief manually, the regenerated version waits for your review.

---

## Architecture

```
Freelancer browser (React SPA)                    Client browser (React SPA, no login)
  /  request workspace + uploads                    /c/<token>  clarification page
  /projects/:id  analysis + rounds + live SSE              │
  /projects/:id/brief  versioned brief editor              │
  owner key (localStorage) → Authorization: Bearer        token in path, Referrer-Policy: no-referrer
            │                                             │
            └──────────────────── HTTPS ──────────────────┘
                                  │
                    Railway single service (FastAPI + SPA)
                    ├─ /api/analyze                 legacy stateless endpoint (unchanged contract)
                    ├─ /api/projects/*              owner-scoped: sources, analyses, rounds, briefs, SSE, changes
                    ├─ /api/client/{token}/*        public, token-scoped round view + answer submission
                    ├─ services/
                    │    ├─ input_processor (per-source masking, segments)
                    │    ├─ document_processor (PDF/DOCX/image OCR/transcript → text + provenance)
                    │    ├─ ai_extractor (multi-source Gemini extraction)
                    │    ├─ validation_engine (deterministic, multi-source, stable keys)
                    │    ├─ semantic_engine (deterministic baseline + Gemini verifier, downgrade-only)
                    │    ├─ intelligence_engine (templates → missing decisions)
                    │    ├─ question_engine (questions + lifecycle/resolution helpers)
                    │    ├─ brief_generator (multi-source, versioned)
                    │    ├─ project_service (ownership, rounds, tokens, answers, resolution, brief versions)
                    │    └─ job_runner (DB-tracked background analyses, coalescing, restart recovery)
                    ├─ SQLAlchemy 2 + Alembic → SQLite (default / volume) or PostgreSQL (DATABASE_URL)
                    └─ events outbox → SSE (polling, Last-Event-ID replay, sync_required, heartbeat)
                                  │
                                  ▼
                    Google Gemini API (masked text extraction · semantic verification · image/scanned-page OCR)
```

Full detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/API.md](docs/API.md) · [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [docs/SECURITY.md](docs/SECURITY.md).

### Technology stack

| Layer | Stack |
| --- | --- |
| Frontend | React 18, TypeScript, Vite 6, Tailwind CSS 3, Lucide React, Framer Motion, react-markdown (minimal history router, no router dependency) |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, official `google-genai` SDK, `pypdf`, `python-docx`, Pillow, Pytest, Ruff |
| Intelligence | Gemini structured extraction, deterministic validation + semantic baseline, Gemini semantic verifier, JSON project templates, question ranking |
| Persistence | SQLite by default (local dev/tests; a Railway volume for production) or PostgreSQL via `DATABASE_URL` (psycopg 3) |
| Real-time | Server-Sent Events backed by a database outbox (fetch stream with bearer auth, `Last-Event-ID` replay, polling fallback) |
| Deployment | Railway single Docker service (SPA + API, migrations at start), local Docker Compose + Caddy alternative |

---

## Features

**Round 2 (preserved)**
- No registration; evidence-first workspace with real highlights positioned from backend character offsets.
- Confirmed scope / Needs clarification / Missing decisions as separate sections, with expandable reasoning.
- Contradiction detection with both statements quoted; Decision centre with prioritised questions and Copy questions.
- Final brief editor with Markdown + live preview, deliverables checklist, Copy brief, local draft restore.
- Honest stage-by-stage progress, actionable errors, sensitive-data masking, prompt-injection screening.

**Round 3 (new)**
- **Persistent projects** with anonymous ownership (`Authorization: Bearer <owner_key>`, stored hashed), a recovery
  code for other devices, key rotation and project deletion.
- **Secure client links:** 256-bit tokens stored only as hashes, round-scoped, expiring (1–30 days), revocable,
  replaceable, rate-limited; expired/revoked/invalid/closed states handled clearly.
- **Client clarification page** (`/c/<token>`): responsive, no login, prioritised questions with context and
  "why it matters", progress, partial submissions, confirmation, and no owner capabilities.
- **Real-time dashboard:** answers, revalidation stages, question statuses and brief versions update without a
  page refresh; reconnect with backoff; visible Live / Reconnecting / Polling / Offline states; polling fallback.
- **Question lifecycle** with resolution logic: an answered question becomes `resolved` only when the answer is
  substantive and revalidation confirms the issue is addressed; vague answers stay `needs_further_clarification`;
  new vague wording introduced by an answer does not resolve the question; resolved contradictions supersede the
  original conflicting statements.
- **Multiple rounds** with answer history and revisions (a revised answer supersedes the previous one as evidence
  while history is kept).
- **Versioned briefs:** every generated/manual/regenerated brief is a version; manual edits use optimistic
  concurrency and are protected by a `pending_review` regenerated version instead of being overwritten.
- **Semantic verification** with per-requirement explanations, optional-wording handling and downgrade-only rules.
- **Multimodal sources:** PDF, DOCX, PNG/JPG/WebP screenshots, transcripts (pasted or uploaded), combined
  analysis, source tabs in the evidence viewer and provenance labels on every requirement, contradiction and brief line.
- **Upload security:** extension allowlist + magic-byte checks, 10 MB/file, 5 files/project, 40k total characters,
  page/block/pixel limits, DOCX zip-bomb guard, encrypted/corrupt/scanned-PDF handling, timeouts, no raw-file retention.
- **Version diff:** "what changed after revalidation" between the two latest analyses.
- **Health** reports AI, database, semantic and OCR status.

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
# Database: SQLite by default (backend/data/briefready.db). Apply migrations:
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API: <http://127.0.0.1:8000/api/health> · interactive docs: <http://127.0.0.1:8000/api/docs>
- The app also creates missing tables at startup for convenience; Alembic is the source of truth for production.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev                 # http://localhost:5173 — proxies /api to 127.0.0.1:8000
```

Or start both together: `bash scripts/dev.sh` (Git Bash / macOS / Linux) or `powershell -File scripts/dev.ps1`.

### 3. Database setup and migrations

| Command | Purpose |
| --- | --- |
| `alembic upgrade head` | Apply all migrations (creates the Round 3 schema) |
| `alembic revision --autogenerate -m "message"` | Create a migration after changing `app/models.py` |
| `alembic check` | Verify models and migrations agree |
| `alembic downgrade -1` | Roll back one migration (use with care) |

- **SQLite (default):** `DATABASE_URL=sqlite:///./data/briefready.db`. WAL mode and foreign keys are enabled.
- **PostgreSQL:** `DATABASE_URL=postgresql+psycopg://user:password@host:5432/briefready`. The same migrations run.

### 4. Tests and lint

```bash
cd backend && .venv/Scripts/python -m pytest --ignore=tests/test_live_gemini.py   # 223 deterministic tests
cd backend && .venv/Scripts/python -m pytest tests/test_live_gemini.py            # 4 live Gemini tests (needs a key)
cd backend && .venv/Scripts/python -m ruff check app tests                        # clean
cd frontend && npm test                                                           # 39 Vitest tests
cd frontend && npm run typecheck && npm run lint && npm run build                 # clean / clean / built
```

Semantic evaluation:

```bash
backend/.venv/Scripts/python scripts/evaluate_semantic.py                         # baseline vs hybrid, cached verdicts
backend/.venv/Scripts/python scripts/evaluate_semantic.py --live                  # refresh Gemini verdicts
```

Browser end-to-end (two independent sessions):

```bash
node scripts/e2e_clarification.mjs http://127.0.0.1:8011
```

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | — | **Required.** Google Gemini API key. Backend only, never in the browser. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Primary Gemini model (new Gemini keys get 404 for `gemini-2.5-flash`). |
| `GEMINI_FALLBACK_MODELS` | empty | Comma-separated fallback models tried when the primary is unavailable. |
| `MAX_INPUT_CHARS` / `MIN_INPUT_CHARS` | `12000` / `20` | Per-source text limits. |
| `GEMINI_TIMEOUT_SECONDS` / `GEMINI_MAX_RETRIES` / `GEMINI_THINKING_BUDGET` | `45` / `2` / `0` | Gemini call behaviour. |
| `RATE_LIMIT_PER_MINUTE` | `10` | Per-IP limit on `POST /api/analyze` (and project creation). |
| `CORS_ORIGINS` | empty | Comma-separated origins; empty = same-origin only. |
| `APP_ENV` | `development` | `production` in deployment (adds HSTS). |
| `FRONTEND_DIST_DIR` | empty | Path to the built SPA served by FastAPI (single-service image). |
| `DATABASE_URL` | `sqlite:///./data/briefready.db` | Persistence backend. Production: `sqlite:////app/data/briefready.db` on a volume, or a PostgreSQL URL. |
| `PUBLIC_BASE_URL` | empty | Base URL used to build client clarification links (empty = derived from the request host). |
| `SHARE_TOKEN_DEFAULT_EXPIRY_DAYS` / `SHARE_TOKEN_MAX_EXPIRY_DAYS` | `7` / `30` | Client link lifetimes. |
| `MAX_UPLOAD_BYTES` / `MAX_FILES_PER_PROJECT` / `MAX_SOURCES_TOTAL_CHARS` | `10485760` / `5` / `40000` | Upload limits. |
| `MAX_PDF_PAGES` / `MAX_DOCX_BLOCKS` / `MAX_IMAGE_PIXELS` / `PROCESSING_TIMEOUT_SECONDS` | `100` / `2000` / `25000000` / `20` | Parsing limits. |
| `OCR_ENABLED` | `true` | Gemini vision OCR for images and scanned PDF pages. |
| `SEMANTIC_VERIFICATION_ENABLED` / `SEMANTIC_MAX_CHECKS` / `SEMANTIC_TIMEOUT_SECONDS` / `SEMANTIC_CONFIDENCE_THRESHOLD` | `true` / `20` / `30` / `0.6` | Semantic verifier. |
| `EVENT_POLL_MS` / `EVENT_RETENTION_DAYS` | `500` / `7` | SSE outbox polling and retention. |
| `CLIENT_RATE_LIMIT_PER_MINUTE` / `CLIENT_SUBMIT_RATE_LIMIT_PER_MINUTE` / `UPLOAD_RATE_LIMIT_PER_MINUTE` | `60` / `10` / `10` | Client-facing and upload rate limits. |
| `MAX_ANSWER_CHARS` | `4000` | Maximum length of one client answer. |

See `.env.example`, `.env.production.example`, `backend/.env.example` and `frontend/.env.example`.

---

## API

All errors are structured: `{"error": {"code", "message", "retryable", "details"}}`.

### Legacy stateless endpoints (Round 2, unchanged)

- `GET /api/health` — status, AI/database/semantic/OCR flags, limits.
- `POST /api/analyze` — `{ "text": "..." }` → `AnalysisResponse` (plain JSON, or NDJSON stage events with
  `Accept: application/x-ndjson`). Nothing is persisted.

### Persistent projects (owner-scoped: `Authorization: Bearer <owner_key>`)

| Method & path | Purpose |
| --- | --- |
| `POST /api/projects` | Create a project from JSON `{text}` or multipart (`text` + `files`); returns the state and the `owner_key` (once). Queues the first analysis. |
| `GET /api/projects` | List projects owned by the key. |
| `POST /api/projects/recover` | Validate a recovery code and list its projects. |
| `GET /api/projects/{id}` | Full project state: analysis, sources, questions with round statuses, rounds, brief versions, share-token metadata. |
| `DELETE /api/projects/{id}` | Delete the project and all stored data. |
| `POST /api/projects/{id}/owner-key/rotate` | Replace the owner/recovery key. |
| `POST /api/projects/{id}/sources` | Add pasted text or uploaded files before re-analysis. |
| `DELETE /api/projects/{id}/sources/{source_id}` | Remove a source. |
| `POST /api/projects/{id}/analyses` | Re-run the analysis (coalesces with a running job). |
| `GET /api/projects/{id}/events` | SSE stream (`after` / `Last-Event-ID`; `once=true` for a single batch). |
| `POST /api/projects/{id}/rounds` | Create a clarification round from `question_ids` (+ `expires_in_days`, `context_message`); returns the share URL and raw token once. |
| `GET /api/projects/{id}/rounds` / `.../rounds/{round_id}` | Round history and statuses. |
| `POST /api/projects/{id}/rounds/{round_id}/close` | Close a round. |
| `DELETE /api/projects/{id}/share-tokens/{token_id}` | Revoke a link immediately. |
| `POST /api/projects/{id}/share-tokens/{token_id}/rotate` | Issue a new link and revoke the old one. |
| `GET /api/projects/{id}/briefs` / `.../briefs/{version_id}` | Version history / a version. |
| `PATCH /api/projects/{id}/brief` | Save a manual edit as a new version (`base_version_id`, `title`, `markdown`); `409 version_conflict` on a stale base. |
| `POST /api/projects/{id}/briefs/{version_id}/apply` | Apply a `pending_review` regenerated version. |
| `GET /api/projects/{id}/changes` | Added/removed/changed requirements between the two latest completed analyses. |

### Public client endpoints (token-scoped, no owner capabilities)

| Method & path | Purpose |
| --- | --- |
| `GET /api/client/{token}` | Project title, context message, shared questions only, progress. `410 link_expired`, `410 link_revoked`, `404 link_invalid`, `410 round_closed`. |
| `POST /api/client/{token}/answers` | Submit partial/full answers (`Idempotency-Key` header recommended). Persists answers as sources and queues revalidation. |

Full reference with examples: [docs/API.md](docs/API.md).

---

## Production deployment (Railway)

**Live:** <https://briefready-ai-production.up.railway.app>

- **Single service:** the root `Dockerfile` builds the React bundle and runs FastAPI serving both the SPA and
  `/api/*` on Railway's dynamic `$PORT`, as a non-root user. The entrypoint (`backend/entrypoint.sh`) runs
  `alembic upgrade head` (with retries for a sleeping database) before starting uvicorn.
- **Persistence (live):** a Railway volume `briefready-ai-volume` is attached at `/app/data` (500 MB, 1 MB used) with
  `DATABASE_URL=sqlite:////app/data/briefready.db`. The entrypoint starts as root only to chown the mounted volume to
  `appuser` (uid 10001), then drops privileges with `setpriv` before running Alembic and uvicorn. PostgreSQL remains
  supported via `DATABASE_URL`.
- **Health check:** `GET /api/health` (returns `status: degraded` with `db_ok: false` if the database is unreachable).
- **Environment:** `GEMINI_API_KEY` (secret), `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `APP_ENV=production`,
  `FRONTEND_DIST_DIR=/app/frontend_dist`, `DATABASE_URL`, `PUBLIC_BASE_URL` (optional), rate limits and Round 3
  flags from the table above.
- **Plan:** Railway Free — $0/month, $5 free usage monthly, no card, 1 replica, 0.5 GB RAM / 1 vCPU, sleeps when idle.
  Usage after the final audit deployment and tests: **$0.0104** current (estimated $0.0199 for the period).
- **Configuration as code:** `.railway/railway.ts` (Railway IaC) declares the service and the existing volume
  `briefready-ai-volume` (500 MB, `asia-southeast1-eqsg3a`) mounted at `/app/data`; `railway config plan` reports
  the configuration is up to date. The deprecated `railway.toml` was retired on 2026-12-27. Run `npm install` at the
  repository root (pins the `railway` IaC SDK) before `railway config plan`.

Full runbook (variables, volume/PostgreSQL options, migrations, rollback, verification, costs, stopping):
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Local production stack (alternative)

```bash
cp .env.production.example .env     # set GEMINI_API_KEY
docker compose up -d --build        # backend runs migrations; SQLite data is kept on the briefready_data volume
curl http://localhost/api/health
```

---

## Testing (actual results, 2026-12-27)

| Suite | Command | Result |
| --- | --- | --- |
| Backend deterministic | `pytest --ignore=tests/test_live_gemini.py` | **234 passed** |
| Backend live Gemini | `pytest tests/test_live_gemini.py` | **4 passed** |
| Backend lint | `ruff check app tests` | clean |
| Frontend Vitest | `npm test` | **51 passed** (6 files) |
| Frontend typecheck / lint / build | `npm run typecheck && npm run lint && npm run build` | clean / clean / built |
| Semantic evaluation (held-out test split, final audit) | `scripts/evaluate_semantic.py` | baseline accuracy 0.767 → hybrid 0.967; macro F1 0.734 → 0.965; contradiction F1 0.500 → 0.909 (live Gemini run, prompt `2633a70756cf9410`, see docs/EVALUATION.md) |
| Round 3 API verification — **production** | `python scripts/verify_round3_production.py https://briefready-ai-production.up.railway.app` | **20/20 passed** (2026-12-27) |
| Two-session browser E2E — **production** | `node scripts/e2e_clarification.mjs https://briefready-ai-production.up.railway.app` | **23/23 passed** (2026-12-27) |
| Round 2 API verification — production | `python scripts/verify_production.py https://briefready-ai-production.up.railway.app` | **65/65 passed** |
| Round 2 legacy browser E2E — production (`/?legacy=1`) | `node scripts/e2e_live.mjs https://briefready-ai-production.up.railway.app` | **27/27 passed** |
| Responsive mobile/desktop — production | `node scripts/e2e_public_responsive.mjs https://briefready-ai-production.up.railway.app` | **16/16 passed** |
| Persistence across a service restart — production | create project + link → `railway redeploy` / `railway restart` → verify | project, brief version, client link and round survived (both tests) |
| Edge-case sweep — production | `/tmp` audit script (not committed) | **28/28 passed** (inputs, uploads, ownership, link isolation, partial answers, rounds, idempotency, concurrency) |
| Live multimodal smoke — production (real Gemini) | PDF, screenshot OCR, DOCX, transcript uploads | all completed with page/paragraph/table/speaker provenance |
| Semantic evaluation (cached verdicts re-run) | `scripts/evaluate_semantic.py` | identical numbers (held-out accuracy 0.767 → 0.967) |
| New-developer check | fresh `git clone` → venv → install → `alembic upgrade head` → `pytest` → `uvicorn`; `npm install && npm run build && npm test` | 232 backend tests, 41 frontend tests, build OK; found and fixed the missing `data/` directory on a fresh clone |

Details, inventory and known gaps: [docs/TESTING.md](docs/TESTING.md).

---

## Security and privacy

- **Projects are persistent.** Stored: extracted source text (including OCR text), source metadata, analyses,
  requirements, evidence offsets, answers, rounds, brief versions and events. **Raw uploaded files are never stored.**
- **Ownership:** the owner key is a 256-bit secret stored only as a SHA-256 hash; the browser sends it as a bearer
  token. One browser owner key can own many projects (the key hash is indexed, not unique); rotating the key
  updates every project that shares it. Client links never grant owner access.
- **Client links:** 256-bit tokens stored hashed, round-scoped, expiring, revocable, rate-limited,
  `Referrer-Policy: no-referrer`, `Cache-Control: no-store`. The full link is shown only once at creation.
- **Masking:** emails, phones, credentials and API keys are masked before text is sent to Gemini. Uploaded images
  and scanned PDF pages are sent to Gemini for OCR (disclosed in the UI).
- **Untrusted data:** document text, transcripts and client answers are wrapped in untrusted-data delimiters;
  injection signals are detected; the validation layer still rejects unverified quotes.
- **Uploads:** allowlist + magic bytes, size/page/pixel/zip-bomb limits, timeouts, corrupted/encrypted handling.
- **Headers:** CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS in production.
- **Deletion:** the owner can delete a project and all its data at any time.

Honest limitations are listed in [docs/SECURITY.md](docs/SECURITY.md).

---

## Known limitations (stated honestly)

- **Support and clarity are separate.** Vague wishes/meta statements ("make it sleek and classy") are reported as
  `uncertain` clarity, not `not_entailed`; the Gemini verifier returns a separate `clarity` field (`clear` / `vague`)
  and vague clarity downgrades as `semantic_uncertain`. A borderline adjective in a concrete statement ("must be
  accurate") can still be judged vague — that is the one hybrid miss on the held-out split.
- **Semantic evaluation is a curated 60-case benchmark** (30 dev + 30 held-out), written for this project; it is not
  a claim of general accuracy. The held-out split was re-run live during the final audit with the clarity prompt
  (earlier prompt: baseline 0.667 / hybrid 0.900; final: 0.767 / 0.967), so it is no longer a pristine untouched
  split. Gemini output is non-deterministic; cached verdicts make the reported numbers reproducible. Live hybrid
  evaluation added ~3.6–4.1 s per case (p95 6.3–7.2 s).
- **Scanned PDFs** rely on Gemini vision OCR; if OCR is unavailable or fails, the upload is rejected with a clear
  message rather than guessing. Image provenance is text-only — no image-region coordinates are claimed.
- **Transcript speaker detection** is pattern-based (speaker labels at line starts); untimed or unlabelled
  transcripts fall back to paragraph segments.
- **Single process.** Rate limiters are in-memory; background jobs are DB-tracked and recovered on restart, but the
  deployment assumes one replica (Railway Free plan). A restart/sleep mid-analysis marks the job interrupted and
  offers retry.
- **Real-time delivery** is SSE polling the events table every 500 ms; event retention is 7 days, after which
  clients receive `sync_required` and refetch state.
- **Masking is best-effort regex** (no names or prose addresses); OCR sends raw image pixels to Gemini.
- **SQLite default** suits one replica; PostgreSQL is supported via `DATABASE_URL` for heavier use.
- **Gemini free-tier quotas** apply; the fallback model chain mitigates provider demand spikes.

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — modules, multi-source pipeline, persistence, SSE, semantic layer, multimodal ingestion, frontend
- [docs/API.md](docs/API.md) — request/response reference, auth, errors
- [docs/TESTING.md](docs/TESTING.md) — test inventory, actual results, E2E journeys, gaps
- [docs/EVALUATION.md](docs/EVALUATION.md) — semantic evaluation dataset, method, actual metrics, limitations
- [docs/SECURITY.md](docs/SECURITY.md) — controls, privacy disclosures and honest limits
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Railway runbook, persistence options, migrations, rollback + local Compose
- [docs/ROUND3_IMPLEMENTATION_PLAN.md](docs/ROUND3_IMPLEMENTATION_PLAN.md) — the approved plan and phase status
- [docs/ROUND3_SUBMISSION_CONTENT.md](docs/ROUND3_SUBMISSION_CONTENT.md) — Round 3 submission content
- [ROADMAP.md](ROADMAP.md) — phase-by-phase checklist and deviations log

## License

Hackathon project — Team OneCoder, CodeWarriors India Round 3.
