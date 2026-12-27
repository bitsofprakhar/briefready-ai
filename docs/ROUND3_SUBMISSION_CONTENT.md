# BriefReady AI — Round 3 Submission Content

**Team OneCoder** · CodeWarriors India 2026 · Final Round
**Tagline:** Build what clients mean, not what developers assume.
**Core principle:** AI proposes. Code verifies.

| Item | Value |
| --- | --- |
| Public application | <https://briefready-ai-production.up.railway.app> |
| Public GitHub repository | <https://github.com/bitsofprakhar/briefready-ai> |
| Local build verified | 2026-12-27 (backend 223 deterministic + 4 live tests, frontend 40 tests, browser E2E 23/23, API verification 20/20) |
| Production deployment | **Deployed 2026-12-27** (deployment `12612908`): persistent volume at `/app/data`, migrations applied, health `ok` / `db_ok: true`; production checks 20/20, 23/23, 65/65, 27/27, 16/16 |

> Everything below reflects the actual implementation in this repository. Numbers are real results from
> 2026-12-27, measured locally and against the public Railway deployment after the approved deploy.

---

## 1. Problem

Freelancers and software teams receive vague, incomplete and contradictory client communication —
often across a message, a PDF, a screenshot and a call transcript. Reading it literally causes wrong
assumptions, scope mismatches and unpaid rework. Generic AI summarisation makes it worse: confident
prose that is not traceable to what the client actually said, and no way to close the loop when the
client answers questions.

## 2. Solution in one paragraph

BriefReady AI turns unstructured client communication into an evidence-backed project brief, then
lets the freelancer share a secure clarification link with the client. The client answers without
an account; the answers arrive live, become new evidence, and the same “AI proposes, code verifies”
pipeline revalidates requirements, resolves what the answer genuinely addresses, flags new
conflicts and regenerates a versioned brief. It accepts PDFs, Word documents, screenshots and
meeting transcripts with page/paragraph/speaker provenance, and it measures its own semantic
verification on an annotated held-out set.

## 3. Three committed improvements — evidence

### 3.1 Real-time client clarification and brief regeneration

| Requirement | Evidence in the codebase |
| --- | --- |
| Persistent projects, sources, analyses, requirements, evidence, questions, rounds, answers, tokens, brief versions | `backend/app/models.py` (17 tables), Alembic migration `bb3f1984a4a1_round3_initial_schema.py`, `backend/app/services/project_service.py` |
| Freelancer ownership without login, recoverable after refresh/reopen | 256-bit owner key stored hashed; bearer auth (`backend/app/dependencies.py`); browser `localStorage`; recovery code + rotation; `tests/test_projects_api.py` |
| Secure client links (unpredictable, revocable, expiring, hashed, round-scoped, rate-limited) | `share_tokens` (SHA-256 hash, expiry, revocation), `validate_share_token`, rotation, close round; `tests/test_clarification_flow.py` |
| Client page without account, partial answers, progress, expired/revoked states | `frontend/src/pages/ClientClarificationPage.tsx`; browser E2E checks on mobile 390×844 |
| Real-time updates without refresh, recovery, fallback, dedupe | `events` outbox + SSE endpoint (`backend/app/routes/projects.py`), `useProject` hook (fetch stream, `Last-Event-ID`, backoff, polling fallback), `tests/test_projects_api.py::test_sse_*`, browser E2E “live notice appears without refresh” |
| Answers become new evidence; revalidation; resolution logic; new conflicts; multiple rounds | `submit_answers` creates `clarification_answer` sources; `run_analysis_sources`; `evaluate_round_resolutions`; `resolved_statements_for_project`; `tests/test_clarification_flow.py` (16 tests) |
| Brief regeneration, version history, manual edit protection | `brief_versions`, `create_generated_brief` (`pending_review` when the current brief is a manual edit), `save_manual_brief` (optimistic concurrency), `apply_brief_version`; frontend brief editor |
| Idempotent, concurrent-safe writes | `Idempotency-Key` + `answer_submissions` unique key + payload hash; unique `(round_question_id, revision_number)`; DB-tracked jobs with coalescing and restart recovery |

### 3.2 Semantic verification and measurable accuracy

| Requirement | Evidence |
| --- | --- |
| Deterministic semantic baseline (paraphrase, negation, optionality, uncertainty) | `deterministic_semantic_check` in `backend/app/services/semantic_engine.py` |
| Meaning-level contradiction, unsupported interpretation, cross-source conflict | Gemini structured verifier (`SemanticVerifier`), rule cross-source contradictions, span-overlap dedupe, quote re-verification |
| Deterministic checks remain the foundation; semantic never confirms | `apply_semantic_verification` is downgrade-only; optional wording never enters confirmed scope; `tests/test_semantic_and_documents.py` |
| Understandable explanations | `Requirement.semantic_checks` (relation, method, confidence, optional, explanation) shown under “Meaning verification” |
| Annotated dataset, separate eval set, reproducible script, metrics | `evaluation/dataset/{dev,test}.jsonl` (30 + 30 cases, 11 categories); `scripts/evaluate_semantic.py`; results in `evaluation/results/`; `docs/EVALUATION.md` |
| Honest reporting | Failures and limitations documented: ambiguous adjectives were not downgraded by the Gemini verifier; contradiction annotation is judgment-based |

**Actual held-out results (test split, 30 cases, live Gemini `gemini-2.5-flash`, 2026-12-27):**

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic baseline | 0.667 | 0.682 | 0.629 | 0.614 | 10 | 10 |
| Hybrid (rules + Gemini) | **0.900** | 0.947 | 0.850 | 0.863 | 3 | 3 |

| Contradiction detection (test, 5 annotated pairs) | Precision | Recall | F1 |
| --- | --- | --- | --- |
| Deterministic baseline | 0.000 | 0.000 | 0.000 |
| Hybrid | **0.833** | **1.000** | **0.909** |

Latency (test split): baseline mean 0.31 ms; hybrid live mean 4,119 ms / p95 5,633 ms (one Gemini call per
case in the evaluation; the product batches up to 20 checks per analysis).

### 3.3 Multimodal requirement intelligence

| Requirement | Evidence |
| --- | --- |
| PDF with page references; scanned PDF handling | `extract_pdf` (`pypdf`), `GeminiOCR.ocr_pdf`, `scanned_pdf_unsupported` |
| DOCX paragraphs and tables | `extract_docx` (`python-docx`), table rows as segments |
| Screenshots/images with OCR, no fabricated coordinates | `extract_image` + `GeminiOCR.ocr_image`, `coordinates_available: false`, `image_ref` |
| Meeting transcripts (pasted/uploaded) with speaker/segment references | `extract_transcript`, speaker turns, `meta.speakers` |
| Provenance on every requirement (source, page, paragraph/table row, speaker, quote) | `EvidenceSpan` provenance fields, `evidence_references` table, source tabs in the evidence viewer, provenance labels in requirement cards and the brief |
| Combined sources and cross-source conflicts | multi-source extraction prompt + `detect_cross_source_rule_contradictions` + semantic cross-source contradictions; `test_combined_source_cross_conflict_is_detected` |
| Upload security, limits, temp cleanup, injection protection, privacy | `document_processor.extract_from_upload`, limits in `config.py`, tests in `tests/test_semantic_and_documents.py` and `tests/test_projects_api.py`; `docs/SECURITY.md` §13 |
| UX: upload area, review extracted content, remove sources, text-only preserved | `RequestWorkspace` upload area, `ProjectPage` sources manager, `/?legacy=1` text-only flow |

**Live multimodal smoke (real Gemini, local server, 2026-12-27):** a 2-page PDF produced 4 confirmed
requirements with `Page 1` / `Page 2` provenance and verified budget/timeline; a PNG screenshot was OCR'd
(“Wireframe: Home page”) and analysed with pasted text; a DOCX + transcript produced requirements with
`Paragraph 1`, `Table row 2`, `speaker: Priya (Client)` and `Priya (Client) — turn 2`.

## 4. Complete list of implemented features

**Round 2 (preserved):** no-registration analysis; evidence verification with character offsets; numbers,
negations, unsupported additions, vague-term detection; rule contradiction detection; six project templates →
missing decisions; prioritised, deduplicated questions; structured brief from confirmed scope only; editable
Markdown brief + preview + checklist + copy + local draft; honest NDJSON stage progress; masking; prompt-injection
screening; structured errors; retries/fallback models; rate limiting; single-service Railway image.

**Round 3 (new):**

- Persistent projects with anonymous owner key, recovery code, rotation, deletion.
- Multi-source analysis (pasted text, PDF, DOCX, PNG/JPG/WebP screenshots, transcripts) with provenance.
- Cross-source contradiction detection; version diff between analyses.
- Secure, expiring, revocable, rotatable, rate-limited client clarification links; round-scoped public view.
- Client clarification page (responsive, no account, partial answers, progress, expired/revoked/invalid states).
- Question lifecycle and resolution logic; multiple rounds; answer revisions and history; idempotent submissions.
- Real-time freelancer dashboard (SSE with reconnect, dedupe, polling fallback, visible connection states).
- Versioned briefs with optimistic concurrency, manual-edit protection (`pending_review` + apply).
- Semantic verification (deterministic baseline + Gemini verifier) with explanations and downgrade-only rules.
- Annotated evaluation dataset + reproducible evaluation script + actual metrics.
- Upload security and privacy disclosures; CSP/COOP/HSTS; health with DB/semantic/OCR status.
- Alembic migrations and a container entrypoint that migrates before starting.

## 5. Architecture and implementation summary

- **Backend:** FastAPI, Pydantic v2, SQLAlchemy 2, Alembic. Services: `input_processor`, `document_processor`,
  `ai_extractor`, `evidence`, `validation_engine`, `semantic_engine`, `intelligence_engine`, `question_engine`,
  `brief_generator`, `project_service`, `job_runner`, `pipeline`. Routes: `analyze` (legacy), `projects`
  (owner + public client), `health`.
- **Frontend:** React 18, TypeScript, Vite 6, Tailwind 3; minimal history router; pages `HomePage`,
  `ProjectPage`, `BriefEditor`, `ClientClarificationPage`, `RecoverPage`, legacy flow; hooks `useProject`
  (SSE), `useAnalysis`, `useBriefDraft`, `useRoute`, `useCopy`, `useHealth`.
- **Data:** SQLite (default/volume) or PostgreSQL via `DATABASE_URL`; 17 tables; append-only answers/briefs/
  analyses; event outbox.
- **Real-time:** SSE over the outbox; `Last-Event-ID`/`after` replay; heartbeat; `sync_required`; 500 ms polling.
- **AI:** Gemini structured extraction (multi-source), Gemini structured semantic verification (batched, capped,
  cached, quote re-verified), Gemini vision OCR for images/scanned PDFs.
- **Deployment:** single Railway Docker service (React build + FastAPI), migrations at start, non-root, dynamic
  `$PORT`, `/api/health`.

Full detail: `docs/ARCHITECTURE.md`, `docs/API.md`.

## 6. Improvements completed after Round 2

| Area | Round 2 | Round 3 |
| --- | --- | --- |
| Persistence | Stateless; refresh loses everything | Projects, sources, analyses, answers, briefs persisted; refresh/restart recovery |
| Client collaboration | Questions copied manually | Secure client link, live answers, revalidation, multiple rounds |
| Brief | Single generated brief + localStorage draft | Version history, manual edits protected, regenerated briefs reviewable |
| Evidence | Single text with offsets | Multi-source with source tabs and page/paragraph/speaker/image provenance |
| Inputs | Text only | Text, PDF, DOCX, screenshots, transcripts, combined |
| Verification | Deterministic lexical rules | + semantic baseline + Gemini semantic verifier + evaluation metrics |
| Conflicts | Within one text | + cross-source and semantic conflicts; resolved conflicts superseded |
| Security | Masking, injection screening, rate limits | + ownership, hashed tokens, upload validation, CSP, client/upload rate limits |
| Testing | 161 + 4 backend, 27 frontend | 223 + 4 backend, 39 frontend, browser E2E (two sessions), production verification scripts, semantic evaluation |

## 7. Testing and evaluation summary (actual)

| Check | Result |
| --- | --- |
| Backend deterministic (`pytest --ignore=tests/test_live_gemini.py`) | **223 passed** |
| Backend live Gemini (`tests/test_live_gemini.py`) | **4 passed** |
| Backend lint (`ruff check app tests`) | clean |
| Frontend Vitest (`npm test`) | **40 passed** (5 files) |
| Frontend typecheck / lint / build | clean / clean / built |
| Alembic upgrade + check | applied; no pending operations |
| Entrypoint with fresh SQLite | 17 tables + `alembic_version`; health `db_ok: true` |
| Browser E2E, two independent sessions (`scripts/e2e_clarification.mjs`, local, real Gemini) | **23/23 passed** |
| Round 3 API verification (`scripts/verify_round3_production.py`, local, real Gemini) | **20/20 passed** |
| Semantic evaluation, held-out test split (live Gemini) | accuracy 0.667 → 0.900; macro F1 0.614 → 0.863; contradiction F1 0.000 → 0.909 |
| Live multimodal smoke | PDF, screenshot OCR, DOCX, transcript all completed with provenance |

The Round 2 production checks (`scripts/verify_production.py` 65/65, `e2e_live.mjs` 27/27,
`e2e_public_responsive.mjs` 16/16) were run against the Round 2 deployment; re-run them after the Round 3 deploy.

## 8. Deployment status (2026-12-27)

- **Live:** <https://briefready-ai-production.up.railway.app> — same service, same domain, Railway Free plan, region
  Southeast Asia, no card, no new service, no plan change.
- **Persistence (Option A, owner-approved):** Railway volume `briefready-ai-volume` attached at `/app/data`
  (500 MB; 1 MB used), `DATABASE_URL=sqlite:////app/data/briefready.db`, `PUBLIC_BASE_URL` set to the public URL.
  SQLite runs in WAL mode with foreign keys and a 30 s busy timeout; the single-replica deployment has one writer.
- **Deployment:** `railway up` → deployment `12612908` SUCCESS. Logs show `Running upgrade -> bb3f1984a4a1, round3
  initial schema` and `Application startup complete`; the entrypoint chowns the mounted volume to `appuser`
  (uid 10001) and drops root privileges with `setpriv` before running migrations and uvicorn.
- **Health:** `status: ok`, `version: 3.0.0`, `ai_configured: true`, `db_ok: true`, `semantic_enabled: true`,
  `ocr_enabled: true`.
- **Production verification (actual):**

| Check | Result |
| --- | --- |
| `scripts/verify_round3_production.py` | **20/20 passed** |
| `scripts/e2e_clarification.mjs` (two independent browser sessions) | **23/23 passed** |
| `scripts/verify_production.py` (Round 2 API checks) | **65/65 passed** |
| `scripts/e2e_live.mjs` (Round 2 stateless flow at `/?legacy=1`) | **27/27 passed** |
| `scripts/e2e_public_responsive.mjs` (mobile + desktop) | **16/16 passed** |
| Persistence across `railway redeploy` | project, analysis, brief version, client link and rounds survived |
| Duplicate submission / revocation | idempotent `200 created:false` / `410 link_revoked` |
| Multimodal uploads (PDF, screenshot OCR, DOCX, transcript) | all completed with provenance |
| Security headers, HTTPS redirect, log audit | passed (no secrets/tokens/answers in logs) |

- **Two production defects were found during verification and fixed before completion:**
  1. the mounted volume was root-owned and migrations could not open the SQLite file — the entrypoint now fixes
     ownership and drops to `appuser` before migrating;
  2. the legacy single-source flow showed no highlights because spans carried `source_id="src_0"` without a
     `sources` list — `EvidenceViewer` now maps them to the original request (regression test added).
- **Usage after deployment and tests:** $0.0070 current (estimated $0.0133) of the $5 monthly free allowance;
  volume 1 MB / 500 MB. No payment method attached.
- **Rollback:** previous deployment ids are listed by `railway deployment list`; migrations are additive. The
  volume holds the only persistent copy of production data — back it up before destructive changes.

## 9. Known limitations and incomplete items (honest)

1. **Railway Free plan limits:** the service sleeps when idle (cold start of a few seconds), one replica, 0.5 GB RAM;
   in-memory rate limiters and SSE polling assume one process. Volume capacity is 500 MB (1 MB used).
2. **Semantic verifier and vague adjectives:** on the held-out set, the Gemini verifier rated vague quality
   words as supported; the product still marks them unclear via the deterministic lexicon, but the semantic
   verifier alone does not catch that class (3/3 `ambiguous_request` misses in the test split).
3. **Evaluation dataset is small and curated** (30 dev + 30 held-out). Gemini output is non-deterministic; cached
   verdicts make the numbers reproducible. The contradiction annotations were completed after the first scoring
   pass (within-source and resolving-answer conflicts added as expected); verdicts were not regenerated.
4. **Scanned PDFs and images** depend on Gemini vision OCR; failures are reported clearly rather than guessed.
   Image provenance is text-only (no coordinates).
5. **Transcripts** are parsed with speaker-label patterns; unlabelled transcripts fall back to paragraphs.
6. **Single-process deployment:** in-memory rate limiters; one replica; SSE polls the events table every 500 ms.
7. **Docker image build** was not run locally (Docker Desktop was not running); the image is built by Railway on
   every `railway up` and was verified in production (migrations, health, E2E).
8. **No local NLI model** was evaluated (chosen for Railway Free plan memory limits); the comparison is rules vs
   rules + Gemini.
9. **Scope change intelligence** (mentioned in Round 2 materials) is covered only as a lightweight version diff
   (`/api/projects/{id}/changes`, “What changed after revalidation”); it is not a separate AI feature. The Round 3
   brief’s three commitments (clarification/regeneration, semantic verification, multimodal) were prioritised.

## 10. Roadmap and future development

1. Back up the Railway volume on a schedule (download the SQLite file) and monitor usage against the $5 allowance;
   re-verify `railway.toml` handling before 2027-01-01 (CLI deprecation warning).
2. Improve the semantic verifier for subjective quality words (feed the lexicon’s ambiguity flags into the prompt).
3. Expand the evaluation set (more real client emails, more indirect contradictions) and add regression tracking
   across model versions.
4. True multi-worker support: shared rate limiting (Redis/DB), worker process for jobs, SSE via LISTEN/NOTIFY on
   PostgreSQL.
5. Richer transcript ingestion (audio transcription, timestamps), table-aware PDF extraction, OCR confidence
   and optional image-region highlighting only when coordinates are reliable.
6. Account-less collaboration refinements: per-question freelancer notes, answer templates, client reminder emails.
7. Optional scope-change comparison between brief versions with cost/timeline impact.
8. Accessibility audit and additional localisation.

## 11. Recommended screenshots for the final PDF

1. **Home — request workspace with upload area** and the project list / recovery section.
2. **Project workspace** after live analysis: source tabs, highlighted evidence, Confirmed scope, Needs
   clarification, Missing decisions, contradictions.
3. **Meaning verification** expanded on a requirement card (semantic checks with explanations).
4. **Decision centre with question selection** (checkboxes, statuses, Share panel).
5. **Share with client — link ready** (link shown once, expiry, copy button) and **Round 1 history**.
6. **Client clarification page on mobile** (390×844): questions, progress, partial answer, submit.
7. **Freelancer live update without refresh:** live notice, Round status strip (`Resolved`), analysis v2.
8. **Brief editor:** version history, regenerated v2, pending-review banner for a manual edit, preview.
9. **Multimodal analysis:** PDF source tab with `Page 1` provenance; DOCX table row; transcript speaker; screenshot OCR note.
10. **Expired / revoked link state** on the client page.
11. **Semantic evaluation summary** (`evaluation/results/latest.md` table) and the architecture diagram.

## 12. Links

- Live application: <https://briefready-ai-production.up.railway.app>
- GitHub repository: <https://github.com/bitsofprakhar/briefready-ai>
- Team: OneCoder
