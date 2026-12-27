# BriefReady AI — Round 3 Implementation Plan

**Status (updated 2026-12-27):** Phase 1 audit complete; Phases 2–6 and 8 implemented and verified locally; Phase 7 deployment pending owner approval of the persistence option. See `ROADMAP.md` for the per-phase status and actual results.
**Date:** 2026-12-27
**Scope:** CodeWarriors India 2026 — Round 3 (final round)
**Core principle (unchanged):** AI proposes. Code verifies.

This document is the Phase 1 deliverable: an audit of the existing Round 2 codebase, a gap analysis
against the Round 3 brief, and a concrete implementation plan with schema, architecture, acceptance
criteria, dependencies, risks and effort estimates. No application code has been changed yet.

---

## 0. Executive summary

BriefReady AI Round 2 is a healthy, working, publicly deployed product: 161 deterministic backend
tests, 4 live-Gemini tests, 27 frontend tests, clean lint/typecheck/build, and a single-service
Railway deployment at <https://briefready-ai-production.up.railway.app>. The pipeline is genuinely
modular and the "AI proposes, code verifies" principle is enforced in code, not just in slides.

Round 3 is a product-completion round, not a rewrite. The three committed improvements in the Round 3
brief are:

1. **Real-time client clarification and brief regeneration** (Phase 2 of the brief).
2. **Semantic verification and measurable accuracy** (Phase 3 of the brief).
3. **Multimodal requirement intelligence** (Phase 4 of the brief).

The existing codebase has **no persistence, no ownership, no client-facing page, no upload pipeline,
no semantic layer and no evaluation framework**. Those are the real gaps. The existing extraction,
validation, intelligence, question and brief modules can be extended rather than replaced.

**Recommended foundation:** SQLAlchemy 2 + Alembic with a `DATABASE_URL` abstraction that supports
both SQLite (local dev/tests) and PostgreSQL (production if approved). The existing stateless
`POST /api/analyze` endpoint is kept for backward compatibility; a new project-oriented API is added
beside it. Real-time sync uses Server-Sent Events backed by a database outbox (no correctness
dependency on in-memory state). Semantic verification is a hybrid: deterministic rules stay the
foundation, and a structured Gemini verifier adds meaning-level checks that can only downgrade or
flag — never upgrade — a requirement into confirmed scope. Multimodal sources are extracted to text
with provenance (page/paragraph/segment/speaker), then flow through the same masking, extraction and
verification pipeline.

**Two decisions need approval before Phase 2 starts** (details in §14 and §20):

- Database hosting on Railway: provision managed PostgreSQL (second service, within the Free plan's
  $5 monthly allowance, no card) **or** use SQLite on a Railway volume attached to the existing
  service. Recommendation: PostgreSQL if approved, with SQLite as the local/test and fallback path.
- Confirm the three commitments above are authoritative. The Round 2 submission materials
  (`docs/SUBMISSION.md`, `docs/SUBMISSION_PDF_CONTENT.md` §10) listed "scope change intelligence" as
  the third commitment instead of semantic verification. The Round 3 brief supersedes that; a
  lightweight version-diff view (added/removed/changed requirements across rounds) is a low-cost
  by-product of the versioned data model and can be included if wanted.

---

## 1. Baseline verification (actual results, 2026-12-27)

All commands were run locally on the existing checkout before any changes.

| Check | Command | Actual result |
| --- | --- | --- |
| Backend deterministic tests | `cd backend && .venv/Scripts/python -m pytest --ignore=tests/test_live_gemini.py` | **161 passed** in 8.59 s |
| Backend live Gemini tests | `cd backend && .venv/Scripts/python -m pytest tests/test_live_gemini.py -v` | **4 passed** in 13.18 s (`gemini-2.5-flash`, real key present locally) |
| Backend lint | `cd backend && .venv/Scripts/python -m ruff check app tests` | **All checks passed** |
| Frontend tests | `cd frontend && npm test` | **27 passed** in 4 files |
| Frontend type-check | `cd frontend && npm run typecheck` | clean |
| Frontend lint | `cd frontend && npm run lint` | clean |
| Frontend build | `cd frontend && npm run build` | built; JS 508.83 kB (158.05 kB gzip), CSS 29.09 kB (6.27 kB gzip); Vite warns one chunk > 500 kB |
| Railway project | `railway status` | project `briefready-ai`, env `production`, service `briefready-ai`, region Southeast Asia, status **Sleeping**, URL active |
| Railway usage | `railway usage` | billing period Dec 22 2026 – Jan 22 2027; current usage **$0.0058**, estimated bill **$0.0113**, soft limit $5, no hard limit, over limit: no |
| Railway volumes | `railway volume list` | **No volumes** in production |
| Railway domain | `railway domain` | `https://briefready-ai-production.up.railway.app` — ACTIVE, target port 8080 |
| Git state | `git status`, `git log` | clean tree on `main`; last commit `8ed5f63` (2026-12-23) |

**Important deployment note observed during the audit:** the Railway CLI warns that Config as Code
(`railway.toml`) is deprecated and that existing files keep working until **2027-01-01**. The current
date is 2026-12-27, so this must be verified during Phase 7 (or migrated) before judging. This is a
deployment risk, not an application bug.

**Documents reviewed:** `README.md`, `ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/API.md`,
`docs/TESTING.md`, `docs/SECURITY.md`, `docs/DEPLOYMENT.md`, `docs/SUBMISSION.md`,
`docs/SUBMISSION_PDF_CONTENT.md`, `Dockerfile`, `railway.toml`, `docker-compose.yml`,
`.env.example`, `.env.production.example`, backend app + tests, frontend src + tests, and the
deployment/verification scripts.

**Round 2 submission PDF:** the repository does not contain the exported Round 2 submission PDF. The
only PDF present is `BriefReady_AI_Claude_Code_Roadmap.pdf` (PDF title: "BriefReady AI - Claude Code
Roadmap", the Round 1 roadmap). The Round 2 submission content exists in
`docs/SUBMISSION_PDF_CONTENT.md` and `docs/SUBMISSION.md`; both are stale in places (they still
describe AWS, pending URLs, 114 tests and "no live AI verification"). `README.md`, `ROADMAP.md`,
`docs/TESTING.md` and `docs/DEPLOYMENT.md` were updated after deployment and are the accurate
Round 2 record. This plan uses those plus the code as the source of truth.

---

## 2. Existing implementation assessment

### 2.1 Backend (FastAPI, Python 3.12)

| Module | What it does today | Round 3 assessment |
| --- | --- | --- |
| `app/config.py` | `pydantic-settings` config; Gemini key/model/fallbacks, limits, rate limit, CORS, `FRONTEND_DIST_DIR` | Extend with `DATABASE_URL`, storage/upload limits, semantic/OCR flags, token lifetimes |
| `app/main.py` | App factory, security headers, CORS, structured 404/422, SPA mount, single-service serving | Extend routers, DB lifespan, new error handlers, CSP/HSTS, auth dependencies |
| `app/routes/health.py` | `GET /api/health` with `ai_configured`; uses `get_settings()` rather than injected `app.state.settings` | Add DB/readiness fields; fix settings injection |
| `app/routes/analyze.py` | `POST /api/analyze` JSON or NDJSON stage stream; per-IP rate limit; structured errors | Keep as legacy stateless endpoint; refactor pipeline underneath for multi-source |
| `app/services/input_processor.py` | Validation, normalisation, masking, injection screening, untrusted-data delimiters, `ProcessedInput` (one text) | Extend to `ProcessedSource` (source id, kind, label, text, mapping, segments) |
| `app/services/ai_extractor.py` | Gemini structured extraction (`ExtractionResult`), retries/backoff, fallback model chain, JSON repair, error mapping | Extend prompt/schema for multi-source provenance, clarification answers and semantic verification; extract shared Gemini call helper |
| `app/services/evidence.py` | Locates quotes in one original string; exact → normalised → partial → fabricated; placeholder restoration | Extend to locate in a named source; return source id + location; keep single-source behaviour |
| `app/services/lexicons.py` | Vague terms, negation regex, budget/timeline cues, 5 contradiction rule pairs | Extend with modality/optionality, cross-source polarity, semantic baseline cues |
| `app/services/validation_engine.py` | Evidence checks, numbers/negations/unsupported additions, ambiguity detection, rule + AI contradictions, classification, budget/timeline, synthesis of unclear entries | Extend to multi-source, stable requirement keys, clarification-aware resolution, semantic verdict integration; keep deterministic foundation |
| `app/services/intelligence_engine.py` + `app/templates/*.json` | 6 project-type templates, coverage, missing decisions, recommendations, priority rules | Reuse; make coverage consider clarification answers as evidence |
| `app/services/question_engine.py` | Builds, links, dedupes and ranks questions (Blocker/High/Medium) | Reuse; add question identity/status mapping for rounds and resolution checks |
| `app/services/brief_generator.py` | Deterministic Markdown brief; deliverables from confirmed scope only; single original request appendix | Extend for multi-source appendix, clarification history, provenance labels, versioned output |
| `app/services/pipeline.py` | Six stages, real `StageReport`s, `AnalysisResponse` assembly | Refactor to run on `list[ProcessedSource]` + optional clarification context; keep legacy adapter |
| `app/utils/masking.py` | Regex masking + reversible placeholders (email, phone, keys, cards, URLs, IFSC, UPI) | Reuse per source; apply to extracted document/transcript text and client answers before AI calls |
| `app/utils/rate_limit.py` | In-memory sliding window per IP, single process | Reuse; add per-token client limits and upload limits; document single-worker assumption |
| `app/utils/logging.py` | Structured metadata-only logging; never logs request text | Reuse; add event/job/project metadata only (no answers, tokens, file contents) |
| `app/utils/errors.py` | `AppError` hierarchy → structured JSON errors | Extend with project/auth/token/upload/DB/conflict error types |
| `app/utils/text.py` | Sentence splitting, content tokens, normalisation | Reuse; extend for transcript segments and page/paragraph offsets |

**Current API contract:** `GET /api/health` and `POST /api/analyze` only. `AnalysisResponse` carries
`request_id`, `original_request`, project info, confirmed/unclear requirements, missing decisions,
contradictions, exclusions, deliverables, recommendations, questions, preferences, budget, timeline,
integrations, constraints, brief, warnings, stages, input stats and extraction metadata.
`EvidenceSpan` is `{start, end, text}` with offsets into the single `original_request`.

**What is genuinely strong (keep and build on):**

- Real deterministic verification: exact/normalised/partial/fabricated quote statuses, character
  offsets, number/negation/unsupported-addition checks, vague-term lexicon with context resolution,
  budget/timeline verification, rule-based contradiction detection.
- Clear module boundaries and a real orchestrator with honest stage reporting.
- Structured, actionable errors and retry/fallback behaviour for Gemini.
- Evidence-first UI with highlights driven by real backend offsets.
- Good regression discipline: 28 live-regression tests, 24-request corpus, production verification
  scripts, honest documentation of limitations.

### 2.2 Frontend (React 18, TypeScript, Vite 6, Tailwind 3)

| File | Current role | Round 3 gap |
| --- | --- | --- |
| `src/App.tsx` | Screen state machine (`input → analyzing → analysis → brief`), error/retry views | No URL routes, no deep links, no browser back/forward, state lost on refresh, no project list/dashboard |
| `src/pages/RequestWorkspace.tsx` | Textarea, samples, character counter, privacy note, health banner | No file upload, no source list, privacy copy says "Nothing is stored on our servers" |
| `src/components/AnalysisWorkspace.tsx` | Split evidence + three sections + contradictions + Decision centre + recommendations | No question selection, no Share with Client, no round/answer statuses, no real-time updates, no version history |
| `src/pages/BriefEditor.tsx` | Markdown editor + preview, checklist, copy, local draft restore | Drafts only in `localStorage`; no server brief versions, no regeneration/merge flow, no conflict handling |
| `src/components/EvidenceViewer.tsx` | Highlights single original request from spans | Single source only; needs source tabs and provenance labels |
| `src/hooks/useAnalysis.ts` | NDJSON stage progress, abort, error state | No project/job model, no SSE, no reconnect, no polling fallback |
| `src/hooks/useBriefDraft.ts` | Local draft keyed by request fingerprint | Needs server-backed versions + optimistic concurrency |
| `src/services/api.ts` | `analyzeRequest` NDJSON reader, `getHealth`, typed `ApiError` | Needs project, source upload, round, client, SSE, brief-version APIs; `Authorization`/`Idempotency-Key` headers |
| `src/types/analysis.ts` | Mirrors backend Pydantic models | Needs source, project, round, answer, brief version, event, semantic check types |
| `src/utils/format.ts`, `highlights.ts`, `samples.ts` | Formatting, highlight builder, samples | Extend for sources/provenance/rounds; preserve highlight correctness |

**Minor issues found:** `App.tsx` passes `errorMessage={state.error && ... ? null : null}` (always
null — dead code); `useAnalysis` keeps state only in memory; no error boundary; `index.html` loads
Google Fonts from `fonts.googleapis.com` (relevant to CSP).

### 2.3 Deployment and operations

- Single Railway service: root `Dockerfile` builds React then runs FastAPI serving SPA + `/api` on
  `$PORT`; non-root user; `railway.toml` sets healthcheck `/api/health`, 1 replica, restart on
  failure; `sleepApplication=true` on Free plan.
- No database, no volumes, no persistent storage of any kind.
- Rate limiting is in-memory per process; single uvicorn worker; fits current design.
- Secrets: `GEMINI_API_KEY` is a Railway service variable, never in the image/frontend; `.env` files
  are git-ignored. No secrets were printed during this audit.
- Local `.env` and `backend/.env` contain a working Gemini key (checked only as a boolean).

### 2.4 Technical debt and architectural limitations (summary)

1. **No persistence or project identity.** Analyses are ephemeral; reload loses everything except a
   localStorage brief draft. No history, no versions, no recovery.
2. **Single-source, single-text assumptions** run through `ProcessedInput`, `EvidenceSpan`,
   validation, questions, brief and `EvidenceViewer`.
3. **No ownership or access control.** Anything added for persistence must introduce ownership and
   token-scoped client access from day one.
4. **No client-facing workflow.** No rounds, no share links, no answers, no status lifecycle.
5. **No real-time channel.** Existing NDJSON streaming is one-way progress for a single request; it
   is not a reconnectable event stream and has no persisted event log.
6. **No semantic layer.** Validation is lexical/rule-based; paraphrase groups are manually curated;
   there is no entailment, modality/optionality, uncertainty or cross-source contradiction check.
7. **No evaluation framework.** Tests are fixtures and observed regressions; there is no annotated
   held-out dataset, no precision/recall/F1 measurement and no baseline-vs-enhanced comparison.
8. **No multimodal ingestion.** No PDF/DOCX/image/transcript handling, no file validation, no
   provenance beyond character offsets.
9. **Frontend has no router, no project dashboard, no SSE, no upload UI, no client page.**
10. **Privacy statements are now inaccurate for Round 3** and must be updated everywhere
    (UI, README, SECURITY, API docs): persistence, stored sources/answers, what is sent to Gemini,
    deletion, link lifetimes.
11. **Deployment config risk:** `railway.toml` deprecation warning with a 2027-01-01 horizon.
12. **Rate limiting and background execution** assume one process; acceptable for the current
    single-replica/0.5 GB plan, but background jobs must be DB-tracked so a restart/sleep cannot
    corrupt state.

---

## 3. Round 3 commitments and gap analysis

### 3.1 Commitment discrepancy (needs confirmation)

| Source | Three Round 3 improvements |
| --- | --- |
| Round 2 submission materials (`docs/SUBMISSION.md` §8, `docs/SUBMISSION_PDF_CONTENT.md` §10) | 1. Dynamic client clarification loop · 2. Multimodal requirement intelligence · 3. **Scope change intelligence** |
| Round 3 brief (authoritative, this task) | 1. **Real-time client clarification and brief regeneration** · 2. **Semantic verification and measurable accuracy** · 3. Multimodal requirement intelligence |

**Recommendation:** follow the Round 3 brief. The versioned analysis/brief model required for
clarification already records what changed between rounds, so a lightweight "what changed" diff
(added/removed/changed requirements and deliverables) can be exposed at low incremental cost if the
judges expect the Round 2 wording. This plan treats semantic verification as the second commitment
and lists the version-diff view as an optional by-product (§11.5).

### 3.2 Gap matrix

| Round 3 requirement | Current state | Gap | Phase |
| --- | --- | --- | --- |
| Persistent projects, sources, analyses, requirements, questions, rounds, answers, evidence, tokens, brief versions | None (stateless) | Full persistence layer + migrations | 2A |
| Freelancer ownership + recovery, no login | None | Anonymous owner key (hashed at rest) + recovery code + rotation | 2A |
| Secure client links (unpredictable, revocable, expiring, hashed, rate-limited, round-scoped) | None | `share_tokens` + public client endpoints | 2B |
| Client clarification page (responsive, partial answers, progress, empty/loading/error/expired states) | None | New `/c/:token` route and page | 2C |
| Real-time dashboard updates without refresh, recovery, fallback, dedupe | NDJSON progress only | DB outbox + SSE + reconnect + polling fallback | 2B/2C |
| Answers as new evidence; multi-source revalidation; resolution logic; new contradictions; supersession | Single-source pipeline | Multi-source pipeline + clarification resolver | 2B |
| Brief regeneration, version history, protect manual edits | Single generated brief + localStorage draft | `brief_versions` + optimistic concurrency + review/apply flow | 2B/2C |
| Question lifecycle (pending/answered/under review/resolved/needs further clarification) | Questions are regenerated each run, no status | Round-question join + status machine + answer history | 2B |
| Multiple rounds, partial answers, duplicate-submission protection | None | Rounds + submissions/idempotency + revisions | 2B |
| Semantic entailment, meaning-level contradiction, unsupported interpretation, paraphrase, negation, optional vs confirmed, cross-source, uncertainty | Lexical rules only | Deterministic semantic baseline + Gemini structured verifier + integration rules | 3 |
| Annotated evaluation dataset (separate eval set), reproducible scripts, precision/recall/F1/FP/FN/latency, baseline vs hybrid, honest reporting | None | `evaluation/` dataset + `scripts/evaluate_semantic.py` + `docs/EVALUATION.md` | 3 |
| PDF, DOCX, screenshots/images, meeting transcripts (pasted/uploaded); scanned PDF handling | Text only | `document_processor` + upload endpoints + OCR/vision + explicit errors | 4 |
| Provenance (filename, page, paragraph/segment, quote, image ref, transcript speaker/segment) | `{start,end,text}` on one text | Extended evidence model + source segments + UI provenance labels | 4 |
| Multi-source conflict detection | Single text only | Cross-source rules + semantic cross-source checks | 3/4 |
| Upload security, limits, temp cleanup, prompt-injection protection, privacy disclosure | No uploads | Validation, size/page caps, zip-bomb guard, timeouts, no raw-file retention, docs | 4 |
| Reliability scenarios (empty/invalid/long/duplicates/refresh/offline/Gemini/DB/SSE/concurrent/mobile) | Partial (input, Gemini errors, retry) | Project/job recovery, SSE fallback, idempotency, error boundary, offline banner, DB errors | 5 |
| Preserve Round 2 tests and behaviour | 161 + 4 + 27 pass | Keep passing; adapt only where contracts intentionally extend | All |
| Production deployment, migrations, health, rollback, docs, submission pack | Working Round 2 deploy | DB provisioning/volume, migration entrypoint, health, rollback plan, docs, `ROUND3_SUBMISSION_CONTENT.md` | 7/8 |

---

## 4. Proposed architecture

### 4.1 System overview

```
Freelancer browser (React SPA)                    Client browser (React SPA, no login)
  /  (request workspace + uploads)                  /c/:token  (clarification page)
  /projects/:id  (analysis + rounds + live)               │
  /projects/:id/brief  (versioned editor)                 │
  owner key in localStorage → Authorization: Bearer       │ token in URL path, Referrer-Policy: no-referrer
  SSE via fetch stream (Authorization header)             │
            │                                             │
            └──────────────────── HTTPS ──────────────────┘
                                  │
                    Railway single service (FastAPI + SPA)
                    ├─ /api/analyze                 (legacy stateless, unchanged contract)
                    ├─ /api/projects/*              (owner-scoped CRUD, sources, analyses, rounds, briefs, events)
                    ├─ /api/client/{token}/*        (public, token-scoped round read + answer submit)
                    ├─ auth dependencies            (owner key hash → project; share token hash → round)
                    ├─ services/
                    │    ├─ input_processor (per source, masking)
                    │    ├─ document_processor (PDF/DOCX/image/transcript → segments + provenance)
                    │    ├─ ai_extractor (multi-source Gemini extraction)
                    │    ├─ validation_engine (deterministic, multi-source, stable keys)
                    │    ├─ semantic_engine (deterministic semantic baseline + Gemini verifier)
                    │    ├─ intelligence_engine (templates → missing decisions)
                    │    ├─ question_engine (questions + lifecycle/resolution helpers)
                    │    ├─ brief_generator (multi-source, versioned)
                    │    ├─ clarification_service (rounds, answers, resolution, regeneration)
                    │    └─ job_runner (DB-tracked background analyses, coalescing, restart recovery)
                    ├─ SQLAlchemy 2 + Alembic → PostgreSQL (production, if approved) / SQLite (local/tests)
                    └─ events outbox table → SSE endpoint (polling, Last-Event-ID, heartbeat)
                                  │
                                  ▼
                    Google Gemini API
                    (masked text extraction · semantic verification · image/scanned-page OCR)
```

### 4.2 Key design decisions

1. **Extend, do not rebuild.** The existing six-stage pipeline, templates, lexicons, question and
   brief generators stay. They are generalized from `ProcessedInput` (one text) to
   `list[ProcessedSource]`; the legacy `/api/analyze` endpoint wraps a single text source so existing
   contracts and tests remain valid.
2. **Project-backed main flow, legacy endpoint preserved.** The main UI creates a project and
   navigates to `/projects/:id`. `POST /api/analyze` remains for compatibility and for the existing
   verification scripts; it does not persist data.
3. **Database-backed correctness.** Jobs, events, tokens, answers, versions and statuses live in the
   database. In-memory structures are caches only. A process restart or Railway sleep cannot silently
   lose an answer or mark an unresolved question resolved.
4. **Outbox-driven SSE.** Every state change commits a row to `events` in the same transaction as
   the state change. The SSE handler polls the table by monotonic event id. This gives replay,
   reconnect, dedupe and multi-worker safety without Redis or WebSockets.
5. **Anonymous owner session with recovery key.** No registration. The server generates a 256-bit
   owner key, returns it once, stores only its SHA-256 hash. The browser keeps it in `localStorage`
   and sends it as `Authorization: Bearer`. The UI can show/copy the same value as a "Recovery code"
   for another browser/device, and can rotate it. Client links never grant owner access.
6. **Deterministic verification remains the gate.** Semantic verdicts can downgrade, flag or add a
   contradiction, but can never confirm a requirement or bypass exact quote verification.
7. **Raw uploads are not persisted.** Only extracted text, provenance metadata and checksums are
   stored. Images/scanned pages are sent to Gemini for OCR (disclosed in the UI and docs); text
   sources are masked before extraction.
8. **Idempotent, versioned writes.** Client answer submission accepts `Idempotency-Key`; brief edits
   use optimistic concurrency (`base_version_id`); analysis versions and brief versions are
   append-only with unique `(project_id, version_number)` constraints.
9. **Single worker, DB-tracked jobs.** The current deployment is one replica, one uvicorn worker.
   Background jobs are claimed with a conditional `UPDATE` and marked interrupted on startup if
   stale, so restart/sleep is recoverable.
10. **No new frontend framework.** Add a small history-based route layer (or a minimal router) and
    keep the existing design system, typography, navy/teal palette and components.

### 4.3 New backend module layout

```
backend/app/
  db.py                      # engine/session, SQLite pragmas, Postgres pool_pre_ping, connect retries
  models/                    # SQLAlchemy 2 models (one module per aggregate)
  repositories/              # data access helpers (projects, sources, analyses, rounds, briefs, events)
  dependencies.py            # owner auth, share-token auth, DB session dependency, rate limits
  routes/
    projects.py              # /api/projects CRUD, sources, analyses, briefs, rounds, share tokens, events
    client.py                # /api/client/{token} public endpoints
    analyze.py               # existing legacy endpoint (unchanged contract)
    health.py                # extended health/readiness
  services/
    document_processor.py    # PDF/DOCX/image/transcript extraction + validation
    source_service.py        # create/remove sources, segments, provenance helpers
    semantic_engine.py       # deterministic semantic baseline + Gemini structured verifier + cache
    clarification_service.py # rounds, answer ingestion, resolution evaluation, regeneration
    job_runner.py            # DB-claimed analysis jobs, coalescing, restart recovery
    brief_service.py         # versioned brief persistence, manual edit, regeneration/review flow
    events.py                # outbox append + SSE polling/replay
    (existing services extended in place)
  alembic/                   # alembic.ini, env.py, versions/
  templates/                 # existing JSON templates
```

### 4.4 Backward compatibility

- `GET /api/health`: existing fields unchanged; add optional `persistence_configured`, `db_ok`,
  `semantic_enabled`, `ocr_enabled`. Existing tests assert subset fields and must keep passing.
- `POST /api/analyze`: request/response unchanged; internally uses the multi-source pipeline with a
  single text source; no persistence.
- `AnalysisResponse` fields keep their names/types. New fields are optional with defaults
  (`sources`, `source_id` on spans, `semantic_checks`, `version`, etc.) so old frontend fixtures and
  tests keep working.
- `Contradiction.detected_by` extends `"ai" | "rules" | "both"` with `"semantic"`; frontend union
  updated.
- Existing 161 deterministic + 4 live backend tests and 27 frontend tests must remain green.

---

## 5. Database schema proposal

### 5.1 Database choice and migrations

- **ORM:** SQLAlchemy 2.x (typed declarative models), sessions per request, short transactions.
- **Migrations:** Alembic; `alembic upgrade head` runs from the container entrypoint before uvicorn
  (with retry/backoff while a sleeping database wakes). Local dev/tests default to SQLite; Postgres
  uses `postgresql+psycopg://` (psycopg 3).
- **SQLite specifics:** WAL journal mode, `foreign_keys=ON`, `busy_timeout`, `check_same_thread=False`,
  `BEGIN IMMEDIATE` for write transactions; Alembic batch mode for constraint changes. Suitable for
  local dev/tests and as a Railway-volume fallback.
- **Postgres specifics:** `pool_pre_ping=True`, pool size small (single worker), `SELECT ... FOR
  UPDATE` for project-level serialization, standard Alembic operations.
- **Migration policy:** additive, backward-compatible migrations; no destructive changes; take a
  backup/export before production migration; previous app image can run against the new schema
  (it ignores new tables) for rollback.

### 5.2 Tables

All primary keys are UUID strings (or bigint autoincrement for `events`). All timestamps are UTC.
`JSON` columns hold structured snapshots where a full analysis snapshot is needed; normalized tables
hold queryable/versioned entities.

#### `projects`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `title` | text, not null | Working title; updated from analysis |
| `project_type` | text | Template key |
| `owner_key_hash` | text, unique, indexed, not null | SHA-256 of 256-bit owner key |
| `version` | integer, not null, default 1 | Optimistic lock / state version |
| `current_analysis_id` | FK `analyses.id`, nullable | |
| `current_brief_version_id` | FK `brief_versions.id`, nullable | |
| `created_at`, `updated_at` | timestamptz | |
| `deleted_at` | timestamptz, nullable | Soft delete (hard delete also supported) |

#### `sources`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK `projects.id` ON DELETE CASCADE, indexed | |
| `kind` | enum: `text`, `pdf`, `docx`, `image`, `transcript`, `clarification_answer` | |
| `label` | text | Filename or "Client request", "Client answer — Q-3 (Round 1)" |
| `content_text` | text, not null | Extracted/original text (unmasked, server-side only) |
| `char_count` | integer | |
| `checksum` | text | SHA-256 of content or original file |
| `meta` | JSON | `{original_filename, mime, size_bytes, page_count, image_ref, ocr_used, ...}` — never raw bytes |
| `status` | enum: `active`, `removed` | Removed sources excluded from future analyses |
| `created_at`, `removed_at` | timestamptz | |

#### `source_segments`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `source_id` | FK `sources.id` ON DELETE CASCADE, indexed | |
| `ordinal` | integer | Page/paragraph/turn order |
| `kind` | enum: `page`, `paragraph`, `table_row`, `speaker_turn`, `text_block` | |
| `label` | text | e.g. "Page 3", "Paragraph 12", "Speaker: Priya — turn 4" |
| `speaker` | text, nullable | Transcripts |
| `page_number` | integer, nullable | PDFs |
| `start_offset`, `end_offset` | integer | Offsets into `sources.content_text` |
| `text` | text | Segment text |
| `meta` | JSON, nullable | e.g. table index, timestamp, model-estimated flag |

Unique `(source_id, ordinal)`. Index `(source_id, start_offset)`.

#### `analyses` (analysis results and versions)

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK `projects.id` ON DELETE CASCADE, indexed | |
| `version_number` | integer, not null | Unique `(project_id, version_number)` |
| `trigger` | enum: `initial`, `clarification_round`, `manual_reanalysis` | |
| `status` | enum: `queued`, `running`, `completed`, `failed`, `interrupted` | Job state |
| `source_manifest` | JSON | `[{source_id, checksum, kind, label}]` snapshot used |
| `result` | JSON | Full `AnalysisResponse` snapshot (for deterministic rendering/history) |
| `extraction_meta` | JSON | Model, attempts, duration, repaired flag |
| `warnings` | JSON | Validation/semantic warnings |
| `error_code`, `error_message` | text, nullable | Safe messages only |
| `job_claimed_at`, `started_at`, `completed_at` | timestamptz, nullable | |
| `created_at` | timestamptz | |

Index `(project_id, version_number)`, `(project_id, status)`.

#### `analysis_sources`

Join table `(analysis_id, source_id)` with `source_checksum` snapshot, PK `(analysis_id, source_id)`.
Records exactly which source versions fed each analysis.

#### `requirements`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `analysis_id` | FK `analyses.id` ON DELETE CASCADE, indexed | |
| `stable_key` | text, indexed | Logical identity across rounds (derived from normalized quote/title/source, or carried forward) |
| `origin_requirement_id` | FK `requirements.id`, nullable | Previous-round requirement this continues |
| `title`, `description`, `category` | text | |
| `proposed_classification`, `final_classification` | text | `confirmed` / `unclear` / `missing` |
| `source_quote`, `quote_status` | text | |
| `is_inferred` | boolean | |
| `constraints`, `ambiguity_terms`, `review_flags`, `classification_reasons` | JSON | |
| `semantic` | JSON, nullable | Semantic verdicts, confidence, explanations |
| `rationale` | text | |
| `superseded_by_requirement_id` | FK `requirements.id`, nullable | Explicit supersession by a later answer |
| `created_at` | timestamptz | |

Index `(analysis_id, final_classification)`, `(project_id, stable_key)`.

#### `evidence_references`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `analysis_id` | FK `analyses.id` ON DELETE CASCADE, indexed | |
| `owner_type` | enum: `requirement`, `contradiction_a`, `contradiction_b`, `exclusion`, `preference`, `integration`, `constraint`, `budget`, `timeline` | |
| `owner_ref` | text | Requirement id / contradiction id / etc. within the analysis |
| `source_id` | FK `sources.id`, indexed | |
| `segment_id` | FK `source_segments.id`, nullable | Page/paragraph/turn containing the quote |
| `start_offset`, `end_offset` | integer | Offsets into `sources.content_text` |
| `quote_text` | text | Exact verified text at offsets |
| `location_label` | text, nullable | "Page 3", "Paragraph 12", "Speaker: Priya — turn 4", "Screenshot: wireframe.png" |
| `page_number`, `speaker` | integer / text, nullable | |
| `image_region` | JSON, nullable | Only if reliably available; otherwise null (no fabricated coordinates) |
| `created_at` | timestamptz | |

Index `(analysis_id, owner_type, owner_ref)`, `(source_id, start_offset)`.

#### `clarification_rounds`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `round_number` | integer | Unique `(project_id, round_number)` |
| `status` | enum: `open`, `closed`, `cancelled` | |
| `analysis_before_id` | FK `analyses.id` | Analysis that produced the questions |
| `analysis_after_id` | FK `analyses.id`, nullable | Revalidation result |
| `created_at`, `opened_at`, `closed_at` | timestamptz | |

#### `round_questions`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `round_id` | FK `clarification_rounds.id` ON DELETE CASCADE, indexed | |
| `question_id` | FK `questions.id` | |
| `question_snapshot` | JSON | Text, why, priority, kind, source quotes, related ids — immutable for the round |
| `status` | enum: `pending`, `shared`, `answered`, `under_review`, `resolved`, `needs_further_clarification`, `withdrawn` | Lifecycle |
| `resolution_summary` | text, nullable | Why it resolved / what is still missing |
| `resolved_by_answer_id` | FK `client_answers.id`, nullable | |
| `resolved_at` | timestamptz, nullable | |
| `created_at`, `updated_at` | timestamptz | |

Unique `(round_id, question_id)`. Index `(round_id, status)`.

#### `questions`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `analysis_id` | FK `analyses.id` | Analysis version that produced it |
| `question_key` | text, indexed | Stable identity across analyses (kind + related ids + normalized text) |
| `priority`, `kind`, `question`, `why_it_matters` | text | |
| `related_requirement_ids`, `related_decision_key`, `source_quotes` | JSON | |
| `created_at` | timestamptz | |

#### `client_answers`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `round_id` | FK `clarification_rounds.id`, indexed | |
| `round_question_id` | FK `round_questions.id`, indexed | |
| `revision_number` | integer, not null | Unique `(round_question_id, revision_number)`; append-only history |
| `answer_text` | text, not null | |
| `source_id` | FK `sources.id` | Answer text as a new evidence source (`clarification_answer`) |
| `submission_id` | FK `answer_submissions.id` | |
| `is_current` | boolean | Latest revision per question |
| `created_at` | timestamptz | |

#### `answer_submissions`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `round_id` | FK, indexed | |
| `idempotency_key` | text, not null | Unique `(round_id, idempotency_key)` |
| `payload_hash` | text | Detect same key with different payload → 409 |
| `response_snapshot` | JSON | Idempotent replay response |
| `created_at` | timestamptz | |

#### `share_tokens`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `round_id` | FK `clarification_rounds.id`, indexed | Token is round-scoped |
| `token_hash` | text, unique, indexed, not null | SHA-256 of 256-bit token; raw token returned once |
| `expires_at` | timestamptz, not null | Configurable (default 7 days, max 30) |
| `revoked_at` | timestamptz, nullable | |
| `revoked_reason` | text, nullable | |
| `use_count`, `last_accessed_at` | integer / timestamptz | Metadata only |
| `created_at` | timestamptz | |

#### `brief_versions`

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `project_id` | FK, indexed | |
| `analysis_id` | FK `analyses.id`, nullable | Null for pure manual edits? Keep analysis ref for generated/regenerated |
| `version_number` | integer | Unique `(project_id, version_number)` |
| `title`, `markdown` | text | |
| `source` | enum: `generated`, `manual_edit`, `regenerated` | |
| `status` | enum: `current`, `pending_review`, `superseded` | `pending_review` protects manual edits |
| `parent_version_id` | FK `brief_versions.id`, nullable | Version chain |
| `base_version_id` | FK `brief_versions.id`, nullable | For manual edits: the version the user edited |
| `content_hash` | text | |
| `created_at` | timestamptz | |

Only one `current` version per project (partial unique index where `status='current'`).

#### `events` (outbox for SSE)

| Column | Type / constraint | Notes |
| --- | --- | --- |
| `id` | bigint identity PK | Monotonic per database; used as SSE event id |
| `project_id` | FK, indexed | |
| `round_id` | FK, nullable | |
| `type` | text | `analysis_started`, `stage_completed`, `analysis_completed`, `analysis_failed`, `answer_received`, `questions_updated`, `round_updated`, `brief_version_created`, `share_token_revoked`, `project_updated`, `sync_required` |
| `payload` | JSON | Minimal, non-sensitive metadata (ids, statuses, counts) — never full answers or source text |
| `created_at` | timestamptz | |

Index `(project_id, id)`. Prune events older than `EVENT_RETENTION_DAYS` (default 7) or keep last
N per project.

### 5.3 Relationships (simplified)

```
projects 1─* sources 1─* source_segments
projects 1─* analyses *─* sources (analysis_sources)
analyses 1─* requirements 1─* evidence_references *─1 sources
analyses 1─* questions 1─* round_questions *─1 clarification_rounds
clarification_rounds 1─* client_answers 1─1 sources (answer source)
clarification_rounds 1─* share_tokens
projects 1─* brief_versions
projects 1─* events
```

---

## 6. Ownership, access control and secure client links

### 6.1 Freelancer ownership (no login)

- On `POST /api/projects`, server generates `owner_key = secrets.token_urlsafe(32)` (256 bits).
- Store `owner_key_hash = sha256(owner_key)` (hex) in `projects.owner_key_hash`; raw key is returned
  once in the creation response.
- Browser stores it in `localStorage` (`briefready.owner_key`) and sends
  `Authorization: Bearer <owner_key>` on all `/api/projects/*` calls.
- Refresh/reopen recovers automatically: `GET /api/projects` with the bearer key lists owned
  projects; `/projects/:id` reloads state from the server.
- **Recovery across browsers/devices:** the UI shows the same value as a "Project recovery code"
  with copy and instructions; entering it on another browser restores access. It is never placed in
  a URL (no referrer/log leakage).
- **Rotation:** `POST /api/projects/{id}/owner-key/rotate` replaces the hash and returns a new key;
  old key stops working immediately.
- **Project deletion:** `DELETE /api/projects/{id}` (owner only) removes project data (cascade),
  fulfilling a real privacy need.
- Non-owned/unknown project ids return **404** (not 403) to avoid enumeration.
- Client-facing endpoints never accept the owner key and never expose owner-only data.

### 6.2 Client share links

- Token: `secrets.token_urlsafe(32)` (256 bits); stored only as SHA-256 hash in `share_tokens`.
- URL: `https://<domain>/c/<token>`; `Referrer-Policy: no-referrer` on all responses so the token
  does not leak via referrer. Uvicorn access log is disabled; structured logs never include tokens.
- Scope: one round of one project. The public endpoint returns only:
  - project title (and an optional freelancer-authored short context message),
  - round number and instructions,
  - the selected questions with their question text, "why it matters", and only the source quotes /
    context explicitly shared for that question,
  - no internal flags, no other questions, no full source documents, no owner data, no brief.
- Server-side checks on every client request: token hash exists, `revoked_at IS NULL`,
  `expires_at > now()`, round status `open`, question belongs to the round.
- Revocation: `DELETE /api/projects/{id}/share-tokens/{token_id}` sets `revoked_at`; immediate.
  Creating a new round/token does not revive revoked/expired ones. Optional rotation endpoint.
- Expiry: default 7 days, configurable per token (1–30 days). `410 link_expired` / `410 link_revoked`
  / `404 link_invalid` with safe messages; the client page shows a clear state.
- Rate limiting: per-IP and per-token sliding windows on client read/answer endpoints (e.g., 60
  read/min, 10 submissions/min); upload endpoints have separate limits.
- `Cache-Control: no-store` on all client API responses; security headers (nosniff, frame deny,
  no-referrer).
- Duplicate submission protection: `Idempotency-Key` header (client-generated UUID per submission)
  unique per round; same key + same payload returns the stored response; same key + different
  payload returns `409 idempotency_conflict`.
- Answer history: new answer for an already-answered question creates a new `client_answers` row with
  `revision_number + 1`; previous revisions remain queryable; only `is_current` is used for
  revalidation. Answers are persisted and committed **before** events are emitted.

### 6.3 Answer → evidence

Each accepted answer creates a `sources` row with `kind='clarification_answer'`, `label` such as
"Client answer — Q-3 (Round 1)", `content_text = answer_text`, one `source_segments` row, and
`meta = {round_id, question_id, answer_id}`. The answer source is included in the next analysis, so
client statements are verified with the same exact-offset evidence machinery as original text and
documents. Original sources are never overwritten.

---

## 7. Real-time synchronization strategy

**Chosen mechanism: Server-Sent Events (SSE) backed by the database `events` outbox**, consumed with
`fetch` streaming (not the native `EventSource`) so the `Authorization: Bearer` header works and the
existing NDJSON reader pattern can be reused. WebSockets are unnecessary (server → client only;
answers are submitted over normal POST) and add connection/proxy complexity. SSE has already been
proven to stream through the Railway edge in Round 2 (NDJSON stage streaming).

### 7.1 Event production

- Any state change (answer received, analysis started/completed/failed, question statuses updated,
  brief version created, token revoked, project updated) inserts an `events` row **inside the same
  database transaction** as the state change. If the transaction rolls back, no event exists.
- Stage events for a running analysis are appended as each stage truly completes (reusing the
  existing `StageReport` callback); they are metadata only.
- Answers are committed before the `answer_received` event and before the revalidation job is
  scheduled.

### 7.2 Event delivery

- `GET /api/projects/{id}/events?after=<event_id>` with owner auth returns
  `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`,
  `Connection: keep-alive`.
- Supports `Last-Event-ID` header and `after` query param (the larger of the two).
- The handler polls the `events` table every `EVENT_POLL_MS` (default 500 ms) for rows with
  `project_id = :id AND id > :cursor ORDER BY id`, emits `id: <event.id>\nevent: <type>\ndata:
  <json>\n\n`, and flushes. A heartbeat comment `: ping\n\n` is sent every 15 s to keep proxies from
  closing an idle stream. A max connection duration (e.g., 25 min) triggers a clean reconnect.
- If the client cursor is older than the retained window (events pruned), send a `sync_required`
  event; the client refetches `GET /api/projects/{id}`.
- Multiple workers/replicas are safe because the outbox is in the database; no in-memory pub/sub.

### 7.3 Client behaviour

- `useProjectEvents(projectId)` opens the fetch stream, tracks `lastEventId`, and updates project
  state from event payloads or by refetching on `sync_required`.
- **Reconnect:** exponential backoff (1 s → 2 s → 4 s → … max 15 s) with jitter; resumes from
  `lastEventId`; on reconnect, also refetches project state to guarantee consistency.
- **Dedupe:** every event has a monotonic id; ids ≤ `lastEventId` are ignored; repeated
  `analysis_completed`/`brief_version_created` events are idempotent in the reducer.
- **Fallback:** if SSE fails 3 times or is unsupported, switch to polling `GET /api/projects/{id}`
  every 5 s and show a "Live updates paused — refreshing periodically" state; a manual refresh
  button is always available.
- **Visible states:** connection indicator (Live / Reconnecting / Offline / Polling), analysis
  progress stages, "Client answered — revalidating…", "New brief version ready".
- **State sync on refresh:** project state is always loaded from the server; no correctness relies
  on in-memory client state.

### 7.4 Background revalidation jobs

- Answer submission (or manual "Re-analyse") creates an `analyses` row with `status='queued'`,
  commits, emits events, then schedules an in-process `asyncio` task.
- A conditional `UPDATE analyses SET status='running' WHERE id=:id AND status='queued'` claims the
  job. If another analysis for the project is already running, the new job stays queued and is
  coalesced after the running one finishes (latest sources snapshot wins).
- On application startup, `running` rows older than a threshold are marked `interrupted`/`failed`
  with an event so the UI can offer retry; `queued` rows are re-scheduled.
- Job completion is a single transaction: persist analysis result, requirements, evidence, question
  statuses, brief version, project pointers, and events. Version numbers are allocated with a unique
  constraint and retry on conflict.
- If the process sleeps or restarts mid-job, no partial state is committed; the client sees the
  failure/interrupted state and can retry.

---

## 8. Clarification lifecycle, revalidation and brief versioning

### 8.1 Question lifecycle

```
pending (generated, not yet shared)
   │ freelancer selects + shares round
   ▼
shared ──(client submits answer)──► answered ──(job starts)──► under_review
                                                                    │
                                      ┌─────────────────────────────┴────────────────────────────┐
                                      ▼                                                          ▼
                                  resolved                                      needs_further_clarification
                              (answer addresses the issue)                 (partial/unrelated/new conflict)
```

- `answered` **never** automatically becomes `resolved`. Resolution is decided by
  `clarification_service` after revalidation:
  - **Contradiction question:** resolved only if the answer explicitly chooses a side (semantic +
    deterministic check against the conflict rule) and no unresolved contradiction remains involving
    those statements. A new conflict introduced by the answer → `needs_further_clarification` and a
    new contradiction flagged.
  - **Missing decision:** resolved only if the answer supplies the decision (concrete value/choice)
    and the updated validation/intelligence engine marks the decision covered. A vague or partial
    answer stays `needs_further_clarification` with a specific follow-up.
  - **Ambiguity / unclear requirement:** resolved only if the answer provides a concrete
    measure/reference/date or explicitly confirms/excludes the item, and the requirement can now be
    classified (confirmed or explicitly excluded) with verified evidence. Otherwise it remains
    unresolved and may be carried into the next round.
  - **Optional/uncertain answers:** if the answer is non-committal ("maybe", "not sure"), status is
    `needs_further_clarification`; nothing enters confirmed scope on uncertainty.
- Resolution evidence and explanation are stored in `round_questions.resolution_summary` and shown
  to the freelancer.
- Multiple rounds: unanswered or `needs_further_clarification` questions can be selected for a new
  round (`round_number + 1`); the previous round's statuses and answers stay in history. A question
  can have answers in multiple rounds; `round_questions` rows are per round.
- Partial submission: the client can answer any subset; unanswered questions remain `shared` (or
  `pending` until answered). Progress indicator shows answered/total.

### 8.2 Revalidation pipeline (multi-source)

Inputs: all active project sources (original text, uploaded documents, transcripts, all current
client answers) + previous analysis + question/round context.

1. **Source processing:** each source gets its own masking map and `ProcessedSource` (original text,
   masked text, segments, mapping).
2. **AI extraction:** multi-source prompt (each source delimited and labelled) → structured proposal
   with `source_id` on quotes; contradictions carry `source_a`/`source_b`; answers are labelled as
   clarification answers so the model can distinguish original statements from later clarifications.
3. **Deterministic validation:** quote located in the named source (or unique match across sources);
   offsets/segments recorded; numbers, negations, vague terms, unsupported additions, optional
   language, contradictions (rule + AI + cross-source); stable requirement keys assigned by matching
   to previous analysis (same source + overlapping quote, or normalized title/source).
4. **Clarification resolution:** evaluate each answered question against the new validated state
   and the answer source; set statuses and summaries; identify resolved contradictions/decisions and
   newly introduced conflicts.
5. **Semantic verification:** run the hybrid semantic layer (§9); it can downgrade/flag/add
   contradictions only.
6. **Intelligence + questions:** recompute missing decisions; update/create questions; preserve
   unrelated confirmed requirements; prevent unsupported requirements from entering confirmed scope;
   mark explicitly superseded requirements (`superseded_by_requirement_id`) and exclude them from
   confirmed scope and deliverables.
7. **Deliverables + brief:** regenerate deliverables from confirmed scope; generate new Markdown
   brief; persist a new `brief_versions` row with the protection rules in §8.3.
8. **Events:** emit `questions_updated`, `brief_version_created`, `analysis_completed`; notify SSE.

### 8.3 Brief versioning and manual edit protection

- Every generated brief is a `brief_versions` row (`source='generated'` or `'regenerated'`,
  `parent_version_id = previous current`). Old versions are never mutated.
- Manual edit (`PATCH /api/projects/{id}/brief` with `base_version_id`, `title`, `markdown`):
  - If `base_version_id != current_version_id` → `409 version_conflict` with the current version;
    the UI offers reload/compare.
  - Otherwise creates a new `brief_versions` row (`source='manual_edit'`, `parent_version_id =
    base`, `base_version_id = base`, `status='current'`); previous becomes `superseded`.
- Regeneration after clarification:
  - Always creates a new `regenerated` version.
  - If the previous current version was a **manual edit**, the new version is stored as
    `status='pending_review'`; the manual version stays `current` until the freelancer reviews the
    diff and clicks **Apply regenerated brief** (which moves current to the regenerated version).
    Manual edits are never silently overwritten.
  - If the previous current version was generated, the new version becomes `current` and the UI
    shows a "Brief updated from client answers" banner with a link to version history.
- `GET /api/projects/{id}/briefs` lists versions with source/status/timestamps; `GET .../briefs/{v}`
  returns a version; restore creates a new manual version based on an older one (no mutation).
- Local `localStorage` draft remains as a fallback, but server versions are the source of truth for
  project-backed briefs.

### 8.4 Idempotency and concurrency

- Answer submission: `Idempotency-Key` + `answer_submissions` unique constraint; payload hash
  mismatch → 409.
- Answer revisions: unique `(round_question_id, revision_number)`; `is_current` flips in the same
  transaction.
- Project writes: `projects.version` optimistic lock; Postgres row lock on project during
  round/answer/brief transitions; SQLite `BEGIN IMMEDIATE`.
- Analysis versions: unique `(project_id, version_number)`; retry on conflict.
- Job coalescing: at most one running job per project; pending jobs pick the latest sources.

---

## 9. Semantic verification and measurable accuracy

### 9.1 Approach decision

Evaluate three options against the real constraints (Railway Free: 0.5 GB RAM / 1 vCPU, single
container, cold starts, Gemini already integrated, no budget for extra paid AI services):

| Option | Accuracy potential | Latency | Memory / image | Cost / ops | Decision |
| --- | --- | --- | --- | --- | --- |
| Local NLI transformer (e.g., small cross-encoder via ONNX) | Good on generic NLI; domain shift on requirements | ~100–500 ms per pair on CPU | Adds ~100–500 MB image/RAM; risks 0.5 GB limit; cold start; build complexity | Free inference but heavy ops | **Rejected** for production; can be mentioned as future work |
| Gemini structured semantic verification | Strong on paraphrase, context, negation, optionality; explainable | One batched call (~2–8 s) on top of extraction | No new heavy deps; reuses existing SDK/retry/fallback | Uses existing Gemini key; bounded by caps/caching | **Chosen** |
| Hybrid: deterministic semantic baseline + Gemini verifier | Best of both; rules stay fast/free; model handles meaning | Baseline <50 ms; Gemini only for candidates | Small | Bounded | **Chosen** |

### 9.2 Deterministic semantic baseline (`semantic_engine.py`, no AI)

Extends existing rules with meaning-level checks that can run offline and are fully testable:

- **Paraphrase-aware verification:** token/stem matching plus expanded paraphrase groups, antonym
  pairs, and a lexical entailment score between the requirement description and its verified quote;
  returns `entailed` / `partially_supported` / `unsupported` / `uncertain` with the matched/missing
  terms. Existing `unsupported_addition` logic is retained; the baseline adds explanations.
- **Context-aware negation:** clause-level negation scope (contrast conjunctions, "not only",
  double negation, "no X but Y"), polarity comparison between quote and description; detects
  dropped/added negation and negated statements proposed as scope.
- **Optional vs confirmed:** modality/optionality cues ("could", "would like", "maybe", "nice to
  have", "optional", "if possible", "consider", "might", "perhaps", "not sure") mark an item
  `optional_suggestion` or `uncertain`; optional items never enter confirmed scope or deliverables.
- **Cross-source contradictions:** rule patterns and polarity/antonym checks applied across sources
  (e.g., "launch by 15 March" vs "no fixed deadline"; "include payments" vs "no payments") on
  topic-aligned clauses; emits contradiction with both source references.
- **Uncertainty handling:** low lexical entailment, unresolved ambiguity, mixed modality or
  conflicting signals → `uncertain` (never silently confirmed).

### 9.3 Gemini structured semantic verifier

- New module `semantic_engine.py` (or `semantic_verifier.py`) using a shared Gemini call helper
  extracted from `ai_extractor.py` (same timeout, retries, fallback models, error mapping).
- **Candidate selection (bounded):** only pairs where deterministic checks pass or are uncertain:
  each requirement with verified evidence vs its quote; requirements vs their source statement;
  cross-source statement pairs with overlapping topics; optionality candidates; contradiction
  candidates. Cap `SEMANTIC_MAX_CHECKS` (default 20 pairs per analysis), batch in one structured
  JSON call where possible.
- **Prompt and schema:** untrusted-data delimiters around every source/quote; `response_schema`
  with:
  - `checks[]`: `{id, claim, evidence_quote, source_id, relation: "entails" | "contradicts" |
    "not_entailed" | "uncertain", confidence: 0..1, optional: bool, explanation, cited_quote}`;
  - `contradictions[]`: `{quote_a, source_a, quote_b, source_b, kind: "direct" | "indirect",
    confidence, explanation}`;
  - `optional_suggestions[]`: `{quote, source_id, reason}`.
- **Verification of model output (non-negotiable):** every cited quote is located in the named
  source with the existing evidence locator. Verdicts citing text that does not exist are dropped
  with a warning. Source ids must exist. Malformed/partial output is repaired or dropped per check;
  failures degrade to the deterministic result (analysis still completes if extraction succeeded).
- **Integration rules:**
  - Confirmed requires: verified evidence + no deterministic blocking flag + semantic relation is
    not `contradicts` / `not_entailed` and not `uncertain` above confidence threshold + not
    optional. Semantic checks can only downgrade `confirmed → unclear` or add flags/contradictions.
  - `not_entailed` / `contradicts` add `semantic_not_entailed` / `semantic_contradiction` flags and
    a plain-language explanation; `uncertain` adds `semantic_uncertain` and keeps the item unclear.
  - Cross-source contradictions are added to `contradictions[]` with `detected_by: "semantic"` and
    both source references; they generate contradiction questions.
  - Optional suggestions are surfaced as optional (not confirmed), never in deliverables.
  - Every decision carries an explanation shown in the requirement details / contradiction card.
- **Caching and cost:** cache verdicts by `(model, sha256(claim), sha256(evidence), source_id)` in a
  table or JSON cache with TTL; repeated revalidation of unchanged requirements reuses results.
  Config flags: `SEMANTIC_VERIFICATION_ENABLED` (default true when key configured),
  `SEMANTIC_MAX_CHECKS`, `SEMANTIC_TIMEOUT_SECONDS`, `SEMANTIC_CONFIDENCE_THRESHOLD` (e.g., 0.6).
- **Degradation:** if the semantic call fails/times out, the analysis completes with deterministic
  results and a visible warning (`semantic_verification_unavailable`); it never blocks the core
  workflow.

### 9.4 Evaluation framework

- **Dataset:** `evaluation/dataset/` with `dev.jsonl` (tuning) and `test.jsonl` (held-out, separate
  and never used for tuning). Target 60–100 annotated cases covering:
  - clear requirements; ambiguous requests; direct contradictions; indirect semantic
    contradictions; negations/exclusions; unsupported AI interpretations; incomplete requests;
    multiple evidence sources; client clarification answers; complex real-world software requests.
  - Each case: `id`, `category`, `sources[]` (text or structured), `claim`/`requirement`,
    `evidence_quote`, `source_id`, `expected_relation` (`entails` / `not_entailed` / `contradicts` /
    `uncertain` / `optional`), `expected_contradiction` (pair labels/booleans), `notes`, and a split
    field. Include a `test` set that is genuinely disjoint from `dev` and from the existing
    regression corpus.
- **Scripts:** `scripts/evaluate_semantic.py` (or `evaluation/run_eval.py`) runs:
  1. deterministic baseline only;
  2. hybrid (deterministic + Gemini semantic verifier, using cached live verdicts or `--live`).
  It outputs per-case results and aggregate metrics to `evaluation/results/` (JSON + Markdown).
- **Metrics:** precision, recall, F1, false positives, false negatives, requirement classification
  accuracy/confusion, contradiction detection precision/recall/F1, and latency (baseline vs hybrid;
  p50/p95). Report actual numbers from the test split; never invent percentages or hide failures.
- **Reproducibility:** cached Gemini verdicts are stored with model name/version and prompt hash so
  the report can be re-run without burning quota; `--live` refreshes the cache. Document model,
  date, dataset sizes, limitations and failure examples in `docs/EVALUATION.md`.
- **Honest reporting:** if the hybrid is not better on some category, say so; include failure
  cases and why. Document that Gemini output is non-deterministic and that the evaluation is a
  curated benchmark, not a claim of general accuracy.

### 9.5 Optional version-diff (Round 2 "scope change" wording)

Because analyses and briefs are versioned, add a small `GET /api/projects/{id}/changes?from=v1&to=v2`
(or compute client-side from stored snapshots) showing added/removed/changed requirements and
deliverables between rounds, with provenance. Low effort (~0.5–1 day), no new AI dependency. Include
only if confirmed as desired.

---

## 10. Multimodal requirement intelligence

### 10.1 Supported inputs

| Type | Extensions | Extraction | Provenance |
| --- | --- | --- | --- |
| Pasted text | — | Existing input processor | Character offsets; paragraph/segment label |
| Meeting transcript (pasted or uploaded `.txt`/`.md`/`.docx`) | text | Speaker/timestamp detection; segments per speaker turn | Speaker, turn index, offsets; label "Speaker: Priya — turn 4" |
| PDF (text layer) | `.pdf` | `pypdf` page-by-page text extraction | Filename, page number, offsets within page/full text, quote |
| PDF (scanned / no text layer) | `.pdf` | Detect low text per page; render pages and OCR via Gemini vision (bounded pages) **or** explicit `scanned_pdf_unsupported` error if OCR disabled/fails | Filename, page number, quote; mark OCR used; no fabricated coordinates |
| Word document | `.docx` | `python-docx` paragraphs + tables in document order | Filename, paragraph/table index, quote |
| Screenshot / image | `.png`, `.jpg`, `.jpeg`, `.webp` | Validate with Pillow; OCR text via Gemini vision | Filename, image reference (source id + sha256), extracted quote; **no image-region coordinates claimed** (stored null; UI states text-only OCR) |

Meeting audio transcription is not required by the brief and is not planned. `.doc`, `.rtf`, `.pages`,
`.heic`, archives and executables are rejected with a clear supported-types message.

### 10.2 Source model and evidence traceability

- Each source stores `content_text` (extracted text) + `source_segments` with `kind`, `ordinal`,
  `label`, `speaker`, `page_number`, `start_offset`, `end_offset`, `text`, `meta`.
- `EvidenceSpan` is extended (backward-compatibly) with `source_id`, `source_label`, `source_kind`,
  `location_label`, `page_number`, `speaker`, `image_ref`. `start`/`end` remain offsets into that
  source's `content_text`; for single-source legacy responses they remain offsets into
  `original_request`.
- Every extracted requirement, contradiction, exclusion, budget/timeline quote carries the source
  and segment. The brief shows provenance labels (e.g., "PDF p.3 — quote"), and the UI lets the
  freelancer switch source tabs in the evidence viewer.
- No fabricated image coordinates: the OCR result is text only; `image_region` is null and the UI
  says text was extracted from the image without visual grounding.

### 10.3 Pipeline integration

- Multi-source extraction prompt: each source is wrapped in delimiters with a source id and label;
  the model must return `source_id` with every quote; quotes must be verbatim within that source.
  Missing/unknown `source_id` is resolved by searching all sources; a unique match is accepted with
  that source; no match/ambiguous → flagged/dropped like a fabricated quote.
- Validation runs per source with that source's masking map and offsets; cross-source rules and
  semantic checks detect conflicts between documents, transcripts and answers.
- Client answers are sources too (`clarification_answer`), so the same provenance and validation
  apply.
- Existing text-only workflow and `/api/analyze` remain unchanged.

### 10.4 Upload and processing security

- **Allowlist + sniffing:** extension allowlist and magic-byte/MIME checks; reject mismatches.
- **Limits (configurable):** per-file size (default 10 MB), files per project (default 5), total
  extracted characters (default 40,000), PDF pages (default 100), DOCX blocks (default 2,000),
  image pixels (default 25 MP), processing timeout (default 20 s per file). Structured errors:
  `file_type_unsupported`, `file_too_large`, `file_corrupt`, `file_encrypted`,
  `scanned_pdf_unsupported`, `too_many_files`, `processing_timeout`, `payload_too_large`.
- **Safe parsing:** encrypted/password PDFs rejected; corrupt files rejected with actionable
  messages; DOCX treated as a zip and checked for zip-bomb ratio/uncompressed size before parsing;
  images validated and re-checked with Pillow (`verify()`), no execution of macros; filenames
  sanitized and never used as paths.
- **Temp files:** parse in memory or in a per-request temp directory removed in `finally`; raw
  bytes are never written to the database or persistent storage. Only extracted text, metadata and
  checksum are stored.
- **Prompt injection:** extracted document/transcript/answer text is untrusted data: wrapped in the
  same delimiters, delimiter breakouts neutralised, injection signals detected; instructions inside
  documents are treated as content, never followed; the validation layer still rejects unverified
  quotes. OCR prompts explicitly instruct the model to return text only and ignore instructions in
  the image.
- **Sensitive data:** text sources (including extracted PDF/DOCX/transcript text and answers) are
  masked before the extraction/semantic AI calls. Images and scanned pages are sent to Gemini for
  OCR before local masking is possible — this is disclosed in the UI and docs. No raw files are
  stored. Document what is stored, what is sent to Gemini, and how to delete a project.
- **Privacy copy update:** replace "stateless / nothing stored" with accurate statements:
  projects, sources (extracted text), analyses, answers and brief versions are stored in the
  project database; raw uploads are not retained; images are sent to Google Gemini for OCR; share
  links are revocable/expiring; the owner can delete the project.

### 10.5 User experience

- Extend the request workspace with a clean upload area: drag-and-drop or browse; accepted types
  and limits shown; paste text and/or add transcript; list of added sources with type icon, name,
  size, page/segment count, extracted preview, and remove button; combined-source analysis; clear
  errors for rejected files; keep the existing text-only flow one click away.
- Evidence viewer: source tabs (Original request, each document, each client answer), highlights
  within the selected source, provenance labels on quotes.
- Brief: original sources appendix with labels; clarification answers section; provenance on
  requirements.

---

## 11. API surface (proposed)

All `/api/projects/*` endpoints require `Authorization: Bearer <owner_key>`; unknown/not-owned →
404. All `/api/client/{token}/*` endpoints are public but token-scoped. All errors use the existing
structured `{"error": {code, message, retryable, details}}` shape.

| Method & path | Purpose |
| --- | --- |
| `POST /api/projects` | Create project with text and/or uploaded files (multipart or JSON text); returns `{project, owner_key, analysis_id}`; starts initial analysis |
| `GET /api/projects` | List owned projects (summary: id, title, type, status, updated_at, counts) |
| `GET /api/projects/{id}` | Full project state: current analysis result, sources, questions + round statuses, rounds, brief versions, share tokens (metadata only), analysis job status, `version` |
| `DELETE /api/projects/{id}` | Delete project and all stored data (owner only) |
| `POST /api/projects/{id}/sources` | Upload/add a source (multipart) before analysis; returns source summary |
| `DELETE /api/projects/{id}/sources/{source_id}` | Remove a source (soft delete) before re-analysis |
| `POST /api/projects/{id}/analyses` | Start/re-run analysis (initial, manual, or after source changes); returns 202 `{analysis_id}`; idempotent while queued |
| `GET /api/projects/{id}/events` | SSE stream (`after`/`Last-Event-ID`); owner only |
| `POST /api/projects/{id}/rounds` | Create clarification round from selected `question_ids`, optional `expires_in_days`, optional `context_message`; returns round + share URL/token (raw token once) |
| `GET /api/projects/{id}/rounds` / `GET .../rounds/{round_id}` | Round history and statuses |
| `POST /api/projects/{id}/rounds/{round_id}/close` | Close/cancel a round |
| `DELETE /api/projects/{id}/share-tokens/{token_id}` | Revoke a share link immediately |
| `POST /api/projects/{id}/share-tokens/{token_id}/rotate` | Issue a new token for the same round and revoke the old one |
| `PATCH /api/projects/{id}/brief` | Save manual edit as a new version (`base_version_id`, title, markdown); 409 on conflict |
| `GET /api/projects/{id}/briefs` / `GET .../briefs/{version}` | Version history / a version |
| `POST /api/projects/{id}/briefs/{version}/apply` | Apply a `pending_review` regenerated version |
| `POST /api/projects/{id}/owner-key/rotate` | Rotate recovery/owner key |
| `POST /api/projects/recover` | Validate a recovery key and return owned project summaries (or use `GET /api/projects`) |
| `GET /api/client/{token}` | Public round: project title, context message, shared questions, progress, status (open/expired/revoked) |
| `POST /api/client/{token}/answers` | Submit partial/full answers with `Idempotency-Key`; persists answers as sources, returns accepted ids/status |
| `GET /api/health` | Existing fields + persistence/DB/semantic/OCR status |
| `POST /api/analyze` | Legacy stateless endpoint (unchanged) |

New error codes: `project_not_found`, `unauthorized_project` (404 semantics),
`link_invalid`, `link_expired`, `link_revoked`, `round_closed`, `question_not_in_round`,
`idempotency_conflict`, `version_conflict`, `answer_required`, `file_type_unsupported`,
`file_too_large`, `file_corrupt`, `file_encrypted`, `scanned_pdf_unsupported`, `too_many_files`,
`processing_timeout`, `payload_too_large`, `database_unavailable`, `analysis_in_progress`.

---

## 12. Frontend plan

- **Routing:** lightweight history-based route layer (`/`, `/projects/:id`, `/projects/:id/brief`,
  `/c/:token`, `/recover`); back/forward supported; unknown routes show a safe not-found state.
- **Request workspace:** existing design + upload area/source list; creates a project and navigates
  to `/projects/:id`; stage progress comes from SSE (with polling fallback); privacy copy updated.
- **Project workspace:** existing analysis workspace + project header (recovery code/delete/share),
  source tabs in evidence viewer, question selection (checkboxes; default blocker/high), **Share
  with Client** modal (link, copy, expiry, revoke, status), clarification rounds panel with question
  statuses and answer history, live connection indicator, "new brief version" banner, retry for
  failed/interrupted analyses.
- **Brief editor:** server-backed versions, save with optimistic concurrency, version history,
  compare/apply regenerated version, manual edit protection banner, keep local draft fallback and
  copy behavior.
- **Client clarification page (`/c/:token`):** responsive, no login, project title + context,
  instructions, prioritized questions with "why it matters" and shared context, textarea per
  question, progress (answered/total), partial submission, submit confirmation, loading/empty/error
  states, expired/revoked/invalid states, mobile-first layout consistent with the editorial design.
- **Recovery:** "Recover a project" input for the recovery code; projects list for the current
  browser.
- **Reliability UX:** error boundary, offline detection banner, retry buttons, disabled/loading
  submit buttons, double-submit protection, 409 conflict handling, accessible labels/focus states.
- **Preserve visual identity:** same tokens (`paper`, `ink`, `teal`, `amber`, `brick`), Fraunces +
  Inter + JetBrains Mono, paper cards, thin borders, no dashboards/gauges/emoji; extend existing
  components.

---

## 13. Deployment and resource assessment (Railway)

### 13.1 Current state (verified 2026-12-27)

- Workspace `bitsofprakhar's Projects`, project `briefready-ai`, environment `production`, service
  `briefready-ai`, region Southeast Asia, **Free plan** ($0/month, $5 free usage per billing period,
  no card), 1 project, 1 service, 0 volumes, 1 replica, service sleeping when idle.
- Current billing period usage: **$0.0058**; estimated bill **$0.0113**; soft limit $5; no hard
  limit; not over limit.
- Domain: `https://briefready-ai-production.up.railway.app` (ACTIVE, port 8080).
- `railway.toml` is flagged deprecated by the CLI; existing files work until 2027-01-01.

### 13.2 Database options and cost estimate

| Option | Services / volumes | Estimated monthly usage | Pros | Cons |
| --- | --- | --- | --- | --- |
| **A. Railway managed PostgreSQL** (recommended if approved) | 2nd service + DB volume (within 3-service limit) | App ≈ $0.01–$0.05/day always awake (measured Round 2 ~$0.04–0.05/day; sleeping lower) + Postgres ≈ 0.15 GB RAM + ~0.01 vCPU + ~0.5–1 GB volume ≈ **$0.10–$1.70/month** depending on sleep/usage. Total well under the **$5** free allowance; no card → no overage charge | Real concurrency, transactions, `FOR UPDATE`, robust migrations, production-grade | Second service to manage; DB sleep/cold-start needs connect retries; must verify Free-plan volume/Postgres support |
| **B. SQLite on a Railway volume attached to the existing service** (fallback / zero-extra-service) | 1 service + 1 volume | Volume ~0.1–1 GB ≈ **< $0.10/month**; app usage unchanged | No second service; simplest ops; single-writer matches single-worker deployment; easy local parity | Single-writer; volume must be supported on Free plan; less concurrency headroom; backup is file copy |
| C. Local/development only | none | $0 | Fast tests | Not production |

**Recommendation:** implement SQLAlchemy + Alembic so both A and B work via `DATABASE_URL`.
Provision **A (PostgreSQL)** only after explicit approval; if approval is withheld or Free-plan
Postgres/volume constraints prevent it, use **B** on the existing service. Do **not** upgrade the
Railway plan, add a card, or create a new project. Verify actual usage after provisioning; if usage
approaches the $5 allowance, the app must remain functional on SQLite fallback or the deployment
must be paused (documented runbook).

### 13.3 App resource impact

- New Python deps: `sqlalchemy`, `alembic`, `psycopg[binary]` (Postgres only), `python-multipart`
  (uploads), `pypdf`, `python-docx`, `Pillow`, optional `pymupdf` (scanned PDF rendering). Estimate
  +30–60 MB image and modest runtime memory; current app averages ~101 MB / max 174 MB of 524 MB,
  so still within 0.5 GB. Avoid heavy ML libraries (torch/transformers) for this reason.
- Cold start: SQLAlchemy import + migration check adds a small delay; DB connection retries on
  wake; keep health endpoint responsive.
- Uploads: max 10 MB/file, processed in memory/temp; cap concurrent uploads; no persistent raw
  files.

### 13.4 Deployment, migrations, health and rollback

- **Migrations:** entrypoint script runs `alembic upgrade head` (with retries for sleeping DB) then
  `uvicorn`. Local Compose backend uses the same entrypoint.
- **Health:** `/api/health` keeps existing fields; add `db_ok`, `persistence_configured`,
  `semantic_enabled`, `ocr_enabled`. Keep HTTP 200 with `status: degraded` when DB/AI is
  unavailable so Railway does not restart-loop while a sleeping DB wakes; add `/api/ready` (503 if
  DB not ready) for readiness checks if needed.
- **Config:** add `DATABASE_URL` (secret/connection string as Railway variable), upload/semantic/
  event settings; never commit real values; update `.env.example` / `.env.production.example`.
- **Rollback:** additive migrations only; old image ignores new tables. Keep previous deployment id
  for `railway redeploy`/rollback. Before migration, export SQLite file or `pg_dump` if Postgres.
- **railway.toml deprecation:** before final deploy, test whether Railway still honors
  `railway.toml` after 2027-01-01; if not, migrate to `.railway/railway.ts` or configure the
  service settings in the dashboard (healthcheck path, restart policy, replicas, sleep) and verify.
- **No URL change:** keep the existing service/domain; no new Railway project.

---

## 14. Phase-by-phase implementation plan

Effort estimates are **focused working days for one senior engineer with AI assistance**, including
tests for the phase but excluding waiting on approvals/external quotas. They are planning estimates,
not commitments; the final schedule depends on the event deadline (confirm in §20).

### Phase 2A — Persistence, ownership, project API (prerequisite for everything else)

**Tasks**
- Add SQLAlchemy/Alembic dependencies, config, DB engine/session, SQLite pragmas/Postgres pool,
  Alembic initial migration for all tables in §5.
- Models/repositories for projects, sources, source_segments, analyses, analysis_sources,
  requirements, evidence_references, events, brief_versions.
- Owner key generation/hash auth dependency; `POST/GET/DELETE /api/projects`, recovery/list,
  rotate; project deletion cascade.
- Source ingestion for text (and scaffold for uploads); analysis job runner (queued/running/
  completed/failed/interrupted) with restart recovery and coalescing.
- Multi-source refactor of `ProcessedInput`/pipeline/validation/evidence/brief behind a
  single-source legacy adapter; keep `/api/analyze` contract and all existing tests green.
- Events outbox + SSE endpoint with `Last-Event-ID`, heartbeat, polling, `sync_required`.
- Health extension; error types; logging updates (no sensitive payloads).

**Acceptance criteria**
- Creating a project persists project/source/analysis/requirements/evidence/brief; `GET
  /api/projects/{id}` returns equivalent data after a full process restart.
- Owner key required; unknown/not-owned project → 404; rotate invalidates old key; delete removes
  data.
- SSE streams analysis stage/completion events; reconnect from last event id replays missed events;
  `sync_required` works when cursor is pruned.
- Existing 161 deterministic + 4 live backend tests still pass; new DB/auth/SSE tests pass.

**Depends on:** approval of DB option. **Estimate:** 3–4 days.

### Phase 2B — Clarification loop backend

**Tasks**
- Questions persistence + `round_questions`; round creation/close; share token creation (hashed,
  expiry, revocation, rotation), client read endpoint with strict field filtering.
- Client answer submission: partial answers, revisions, idempotency, payload hash, rate limits,
  answer-as-source creation, events, job trigger.
- Revalidation pipeline with clarification context; stable requirement keys; supersession;
  resolution evaluator per question kind; multiple rounds; answer history.
- Brief versioning + manual edit with optimistic concurrency + regeneration pending-review flow.
- Cross-source contradiction handling (deterministic baseline; semantic in Phase 3).

**Acceptance criteria**
- Two independent sessions: freelancer creates project, selects questions, creates link; client
  opens without login, submits partial then remaining answers; freelancer receives events without
  refresh; revalidation resolves only genuinely addressed questions; unanswered/partial stay
  unresolved; new conflicts flagged; brief regenerated; previous versions and manual edits
  preserved.
- Duplicate submission with same idempotency key returns the same result; concurrent answers do not
  corrupt state; revoked/expired links rejected; token only returns shared questions.
- Multiple rounds work; answers from round 1 remain in history; round 2 re-asks unresolved items.
- Tests for lifecycle, auth, tokens, idempotency, concurrency, versions, regeneration.

**Depends on:** 2A. **Estimate:** 4–5 days.

### Phase 2C — Frontend project flow, client page, real-time UI

**Tasks**
- Route layer + project-backed request workspace + upload area placeholder (full uploads in Phase
  4); project workspace with SSE hook/reconnect/polling fallback/connection states; refresh
  recovery; browser back/forward.
- Question selection + Share with Client modal (copy link, expiry, revoke, status); rounds panel
  with statuses, answer history, resolution explanations; live update banners; brief version
  history/compare/apply; manual edit save/conflict handling; recovery key UI; delete project.
- Client clarification page (`/c/:token`) with all states; responsive/mobile; accessibility.
- Error boundary/offline handling; update privacy copy; preserve design tokens.

**Acceptance criteria**
- Two browser sessions complete the full clarification journey end-to-end without manual refresh
  on the freelancer side; refresh during/after analysis recovers; SSE disconnect reconnects or
  falls back to polling visibly; revoked/expired links show clear client states; mobile 390×844
  works; existing frontend tests updated/passing.

**Depends on:** 2A/2B (can start UI against contracts in parallel). **Estimate:** 4–5 days.

### Phase 3 — Semantic verification and evaluation

**Tasks**
- Deterministic semantic baseline (entailment/paraphrase, negation scope, optionality, cross-source
  contradictions, uncertainty) with explanations; unit tests.
- Shared Gemini helper + structured semantic verifier with quote verification, candidate caps,
  caching, config flags, graceful degradation; integrate into pipeline/response/UI.
- Build annotated dataset (`dev`/`test`, separate held-out), evaluation script, cached live runs,
  metrics (precision/recall/F1/FP/FN/classification/contradiction/latency), baseline vs hybrid.
- Document actual results/limitations in `docs/EVALUATION.md`; expose explanations in UI.

**Acceptance criteria**
- Semantic layer cannot upgrade to confirmed; fabricated semantic citations are dropped; optional
  suggestions never enter confirmed scope/deliverables; cross-source contradictions appear with
  both sources.
- Evaluation runs reproducibly; test split results and latency reported honestly; tests cover
  semantic baseline, verifier parsing/validation/degradation and integration.
- Live Gemini semantic checks verified on sample cases (subject to quota).

**Depends on:** 2A multi-source pipeline; can overlap 2B/2C. **Estimate:** 3–4 days.

### Phase 4 — Multimodal requirement intelligence

**Tasks**
- `document_processor`: PDF (text layer, scanned detection + optional Gemini OCR with explicit
  error fallback), DOCX (paragraphs/tables), images (validation + Gemini vision OCR, no fabricated
  coordinates), transcripts (speaker/segment detection), text/markdown.
- Upload endpoints (multipart), allowlist/magic-byte checks, size/page/pixel/zip-bomb limits,
  timeouts, temp cleanup, no raw-file persistence; source CRUD; provenance model + extended
  evidence spans; multi-source prompt/schema; cross-source validation.
- Frontend upload/source management, source tabs/provenance labels, combined-source analysis,
  privacy disclosures (images sent to Gemini; raw files not stored).
- Tests for each format, corrupt/unsupported/oversized/encrypted/scanned files, prompt injection in
  documents, provenance offsets, combined sources.

**Acceptance criteria**
- PDF, DOCX, PNG/JPG screenshot, pasted/uploaded transcript each produce verified evidence with
  filename/page/paragraph/segment/speaker provenance; combined sources work; conflicts across
  sources detected; scanned PDF either OCR'd with provenance or rejected with clear error; raw
  files not persisted; text-only flow unchanged; security tests pass.

**Depends on:** 2A multi-source + 3 semantic for cross-source checks (deterministic cross-source can
ship first). **Estimate:** 4–5 days.

### Phase 5 — Product completeness, reliability and security

**Tasks**
- Walkthrough as a first-time judge; fix UX friction; ensure main workflow needs no assistance.
- Reliability matrix: empty/invalid/long inputs, unsupported/corrupt files, duplicate clicks,
  refresh during/after analysis, back/forward, offline, Gemini failure/rate limit/timeout, invalid/
  expired/revoked links, DB failure, SSE interruption, concurrent answers, partial submissions,
  mobile.
- Security review: CSP/HSTS, CORS headers/methods, rate limits (client/upload), token handling,
  logging audit, secret scan, no raw content in logs/errors, XSS/Markdown safety, dependency pins.
- Privacy statements updated in UI/docs; retention/deletion documented; health/readiness.

**Acceptance criteria**
- Every listed scenario has a defined state/action and a test or documented manual verification; no
  primary workflow hangs or fails silently; mobile checks pass; security review checklist clean.

**Depends on:** 2–4. **Estimate:** 2–3 days.

### Phase 6 — Comprehensive testing

**Tasks**
- Keep and rerun 161 deterministic + 4 live backend tests and 27 frontend tests; update/extend for
  new contracts.
- Backend: DB persistence, API contracts, authorization, token generation/revocation/expiry,
  clarification lifecycle, multiple rounds, evidence versioning, duplicate submissions, concurrent
  updates, semantic verification, multimodal extraction, brief regeneration, error handling.
- Frontend: project creation, analysis results, question selection, link sharing, client answer
  submission, real-time updates, refresh recovery, brief regeneration, uploads, loading/error
  states, mobile.
- E2E (Playwright/Chrome via existing `scripts/.shotdeps`): all 10 journeys in the brief:
  1) text analysis + brief editing; 2) two-session clarification; 3) multiple rounds; 4) semantic
  contradiction; 5) PDF; 6) DOCX; 7) screenshot; 8) transcript; 9) combined sources; 10) invalid
  inputs/refresh/repeated actions. Include live Gemini runs where possible.
- Record actual counts/failures/fixes; no fabricated results.

**Acceptance criteria**
- All suites pass (or failures documented with cause); E2E journeys pass locally; live runs recorded
  with date/model; `docs/TESTING.md` updated with real numbers.

**Depends on:** 2–5 (interleaved). **Estimate:** 3–4 days (largely overlapping with feature tests).

### Phase 7 — Production deployment and documentation

**Tasks**
- Provision approved DB option (Postgres or SQLite volume) on the existing Railway service/project;
  set `DATABASE_URL` and new env vars securely (never printed); run migrations; verify health.
- Deploy via `railway up`; verify public URL unchanged; run production smoke tests, two-session
  clarification, upload smoke, SSE through Railway edge; check logs for sensitive data.
- Rollback plan tested/documented; `railway.toml` deprecation verified/migrated.
- Update README (overview, features, architecture diagram, stack, local setup, env examples, DB
  setup/migrations, Docker, API, testing, semantic evaluation results, security/privacy, deployment,
  known limitations, roadmap), docs (`ARCHITECTURE`, `API`, `TESTING`, `SECURITY`, `DEPLOYMENT`,
  `EVALUATION`, `ROUND3_IMPLEMENTATION_PLAN` status).

**Acceptance criteria**
- Production URL serves updated app; health ok; migrations applied; persistent data survives a
  redeploy; two independent browser sessions complete the clarification workflow on the public URL;
  no secrets in repo/logs/bundle; rollback documented; README lets another developer clone and run
  independently.

**Depends on:** 2–6 and infrastructure approval. **Estimate:** 1.5–2 days.

### Phase 8 — Final Round submission content

**Tasks**
- `docs/ROUND3_SUBMISSION_CONTENT.md`: final links, implemented feature list, architecture,
  improvements since Round 2, evidence for each of the three commitments, actual testing/evaluation
  results, roadmap/future plans, known limitations, recommended screenshot list.
- Clearly separate implemented vs future; list any incomplete commitments and genuine technical
  reasons; do not submit the form.

**Acceptance criteria**
- Every claim traceable to code/tests/results; actual numbers; no invented metrics; screenshots list
  matches the final UI.

**Depends on:** 7. **Estimate:** 0.5–1 day.

### Effort summary

| Phase | Estimate (focused days) | Critical path |
| --- | --- | --- |
| 1 Audit & plan | 0.5 (done) | — |
| 2A Persistence/ownership/project API | 3–4 | yes |
| 2B Clarification backend | 4–5 | yes |
| 2C Frontend project/client/real-time | 4–5 | parallel with 2B |
| 3 Semantic verification + evaluation | 3–4 | parallel after 2A |
| 4 Multimodal intelligence | 4–5 | after 2A; parallel with 3 |
| 5 Reliability/usability/security | 2–3 | after 2–4 |
| 6 Comprehensive testing/E2E/live | 3–4 | interleaved |
| 7 Deployment & docs | 1.5–2 | after 2–6 |
| 8 Submission content | 0.5–1 | after 7 |
| **Total** | **~26–37 days single-threaded; ~18–26 with parallel work/AI assistance** | |

**If the deadline is tight (minimum committed scope):** deliver 2A+2B+2C (clarification), 4
(PDF/DOCX/image/transcript with provenance), and 3 with a smaller but genuine held-out evaluation
(≥40 cases) — in that order. Do not drop tests or the deployment verification. Confirm the deadline
before scheduling.

---

## 15. Testing strategy (details)

- **Backend unit/integration:** pytest + a temporary SQLite database fixture; inject fake Gemini
  extractor/semantic verifier; keep live tests skipped only when no key. New test modules:
  `test_db_models.py`, `test_project_api.py`, `test_ownership_and_tokens.py`,
  `test_clarification_flow.py`, `test_realtime_events.py`, `test_brief_versions.py`,
  `test_semantic_engine.py`, `test_document_processor.py`, `test_multimodal_api.py`,
  `test_reliability.py`, plus updates to existing modules.
- **Concurrency tests:** two answers submitted concurrently; duplicate idempotency key; brief edit
  conflict; job coalescing; simulated restart/interrupted job.
- **Frontend:** Vitest + Testing Library for new hooks/components; mock `fetch`/SSE streams;
  existing tests preserved/updated.
- **E2E:** Playwright (Chrome) scripts for the 10 journeys; two browser contexts for freelancer vs
  client; mobile viewport; live Gemini runs recorded separately from mocked/controlled runs.
- **Evaluation:** `scripts/evaluate_semantic.py` with cached and `--live` modes; results committed
  under `evaluation/results/`.
- **Production verification:** extend `scripts/verify_production.py` and add
  `scripts/e2e_clarification.mjs` for the public URL.

---

## 16. Documentation plan

| Document | Updates |
| --- | --- |
| `README.md` | Round 3 overview/features, architecture diagram, stack, local setup, env examples (no secrets), DB setup/migrations, Docker, API summary, testing commands, evaluation results, security/privacy, deployment, known limitations, roadmap |
| `docs/ARCHITECTURE.md` | Multi-source pipeline, persistence, ownership, SSE outbox, semantic layer, multimodal ingestion, frontend routes |
| `docs/API.md` | New project/client/events/brief endpoints, auth, errors, examples |
| `docs/TESTING.md` | Actual Round 3 counts, E2E journeys, live results, fixes |
| `docs/SECURITY.md` | Persistence/ownership/tokens/uploads/CSP/rate limits/privacy disclosures/limitations |
| `docs/DEPLOYMENT.md` | DB provisioning, migrations, env vars, rollback, railway.toml deprecation, resource usage |
| `docs/EVALUATION.md` (new) | Dataset description, methodology, actual metrics, baseline vs hybrid, latency, limitations |
| `docs/ROUND3_IMPLEMENTATION_PLAN.md` (this file) | Mark phases complete with real dates/results as work proceeds |
| `ROADMAP.md` | Round 3 phases checklist and deviations log |
| `docs/ROUND3_SUBMISSION_CONTENT.md` (new) | Submission-ready content (Phase 8) |

Privacy copy must be updated in `RequestWorkspace.tsx`, `README.md`, `docs/SECURITY.md`,
`docs/API.md` and the client page to reflect persistent storage, uploaded content, OCR to Gemini and
deletion.

---

## 17. Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Railway Free plan limits (0.5 GB RAM / 1 vCPU / $5 usage / sleeping) with DB + new deps | Analysis or DB failures under load; service pausing | Keep deps light (no ML libs), cap uploads/semantic checks, measure usage after deploy, retry DB connect, fallback SQLite option, no plan upgrade without approval |
| Postgres not available/unsupported on Free plan or DB sleep causes connection errors | Persistence unavailable | Verify before provisioning; `pool_pre_ping` + connect retries; health degraded (not crash loop); SQLite volume fallback |
| `railway.toml` deprecation after 2027-01-01 | Deploy config ignored | Test before final deploy; migrate to `.railway/railway.ts` or dashboard settings; verify healthcheck/restart/replicas |
| Gemini quota/rate limits (extraction + semantic + OCR + revalidation) | Failed analyses, slow eval | Batch semantic checks, cache verdicts, cap checks/pages, fallback model chain, graceful degradation, retry UX, run eval with cached results |
| Semantic evaluation is non-deterministic / hard to reproduce | Unreliable metrics or unfair claims | Separate held-out set, cached live verdicts with model/prompt hash, report actual numbers and failures, no invented metrics |
| OCR accuracy and scanned PDFs | Wrong/missing text or unreliable coordinates | Text-layer-first; explicit `scanned_pdf_unsupported` error when OCR not reliable; never fabricate image coordinates; show provenance |
| Prompt injection via uploaded documents/answers | Model misbehaviour | Untrusted delimiters, neutralisation, injection signals, deterministic validation gate, OCR prompt hardening, tests |
| Privacy exposure from persistence and images sent to Gemini | User trust/legal | Accurate disclosures, owner-only access, revocable/expiring tokens, no raw-file retention, deletion endpoint, masking, logs audit |
| Concurrency/race conditions in answers/revalidation/brief edits | Corrupt state | DB constraints, idempotency, optimistic locks, row locks, job coalescing, unique version numbers, tests |
| Single-process background jobs interrupted by sleep/restart | Stuck analyses | DB job states, startup recovery, interrupted event + retry, no partial commits |
| Scope/time pressure across three large features | Incomplete commitments | Phase order by dependency, minimum committed scope, honest reporting of incomplete items, avoid unrelated features |
| Round 2 commitment wording mismatch (scope change vs semantic) | Judge expectation mismatch | Confirm with user; include lightweight version diff as optional by-product |
| Existing tests/E2E scripts break from routing/pipeline changes | Regression | Legacy `/api/analyze` adapter, backward-compatible response fields, update tests deliberately, rerun after every phase |
| XSS stealing owner key from localStorage | Unauthorized project access | React escaping, no raw HTML, CSP (allow Google Fonts explicitly), no third-party scripts, key rotation, project deletion |
| Token leakage via URLs/logs/referrer | Unauthorized client access | `Referrer-Policy: no-referrer`, no access logs, no tokens in structured logs, hashed at rest, expiry/revocation, rate limits |

---

## 18. Open decisions / approvals required

1. **Plan approval** — approve this plan to begin Phase 2A.
2. **Three commitments** — confirm the Round 3 brief's three commitments (clarification, semantic
   verification, multimodal) are authoritative; confirm whether to include the optional version-diff
   view (Round 2 "scope change intelligence" wording).
3. **Database hosting** — approve provisioning Railway managed PostgreSQL (second service + volume,
   within the Free plan's $5 allowance, no card, no plan upgrade; estimated ~$0.10–$1.70/month
   depending on sleep/usage) **or** choose SQLite on a Railway volume attached to the existing
   service (no second service; estimated <$0.10/month). Recommendation: PostgreSQL if approved,
   SQLite as local/test and fallback.
4. **Image/scanned-page OCR privacy** — confirm it is acceptable to send uploaded images (and
   scanned PDF page images, if OCR is enabled) to Google Gemini for OCR, with disclosure that raw
   files are not stored. If not acceptable, images will be rejected or local OCR evaluated (heavier).
5. **Main flow change** — confirm the main UI becomes project-backed (creating a persisted project
   on Analyse) while `POST /api/analyze` remains as a stateless legacy endpoint.
6. **Event deadline** — confirm the Round 3 submission deadline so the plan can be compressed or
   scoped accordingly (see effort summary).
7. **Round 2 PDF** — confirm there is no separate Round 2 submission PDF to review beyond the
   repository documents listed in §1.

---

## 19. Definition of done (Round 3 acceptance criteria)

A judge can open the public URL and, without assistance or registration:

1. Analyse a text request and edit/copy the brief (Round 2 preserved).
2. Create a project, select questions, share a secure link, have a client answer in a separate
   browser session, see the answers arrive without refresh, and see requirements, contradictions,
   questions and the brief regenerate — with persistence across restarts and manual edits preserved.
3. See semantic verification explanations and honest, reproducible evaluation metrics comparing the
   deterministic baseline with the hybrid approach.
4. Upload a PDF, DOCX, screenshot and transcript (alone and combined), see extracted requirements
   with exact quotes and provenance, and see cross-source conflicts detected.
5. Encounter clear, actionable states for invalid/expired/revoked links, bad files, network/AI/DB
   failures, refreshes and repeated clicks, on desktop and mobile.
6. Read accurate privacy/security documentation and a README that lets another developer clone and
   run the project.
7. See genuine git history and real test/evaluation results — no fabricated dates, claims or
   metrics.

---

*End of Phase 1 plan. Implementation will not begin until the plan and the decisions in §18 are
approved.*
