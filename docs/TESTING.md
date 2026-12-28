# Testing & Quality Assurance

All results below are from actual local runs on this machine (Windows 11, Python 3.12.6, Node 26.2, npm 11.13,
Docker 29.9.3). Nothing in this document is estimated.

## Summary

| Check | Command | Actual result |
| --- | --- | --- |
| Backend tests | `cd backend && .venv/Scripts/python -m pytest` | **165 passed, 0 skipped** (includes the 4 live Gemini tests, run with a real key) |
| Backend deterministic tests | `cd backend && .venv/Scripts/python -m pytest --ignore=tests/test_live_gemini.py` | **161 passed** |
| Backend lint | `cd backend && .venv/Scripts/python -m ruff check app tests` | **All checks passed** |
| Frontend tests | `cd frontend && npm test` | **27 passed** in 4 files |
| Frontend type-check | `cd frontend && npm run typecheck` | clean |
| Frontend lint | `cd frontend && npm run lint` | clean |
| Frontend production build | `cd frontend && npm run build` | built (`dist/`), main JS ≈ 508 kB / 158 kB gzip, CSS ≈ 29 kB / 6 kB gzip |
| Docker production stack | `docker compose up -d --build` | both images built; `backend` healthy, `web` healthy |
| Production routing via Caddy | `curl http://localhost/` and `/api/health` | `200` HTML; `{"status":"ok",…}` JSON; `/api/analyze` with short text → structured `422`; security headers present; port 8000 not reachable from host |
| Live Gemini tests | `cd backend && .venv/Scripts/python -m pytest tests/test_live_gemini.py -v` | **4 passed** (~17s total, `gemini-2.5-flash`, 1 attempt each) |
| 12 real-world requests, live Gemini | `cd backend && .venv/Scripts/python ../scripts/eval_real.py` | all 12 completed; 14 bugs found and fixed, then re-verified — see [Live AI verification](#live-ai-verification-real-gemini) |
| Live browser E2E (Playwright + Chrome → Vite → FastAPI → Gemini) | `node scripts/e2e_live.mjs http://localhost:5173` | **27/27 checks passed** |

> Live Gemini has been exercised with a real key. Model output varies slightly between runs, so the deterministic
> safeguards are regression-tested against the cases observed. See [Live AI verification](#live-ai-verification-real-gemini).

---

## Backend tests (pytest)

### `tests/test_input_processor.py` — Phase 2 (9 tests)
Empty / too-short / oversized rejection; original preserved and normalised separately; masking of emails, phone
numbers, credentials, API keys; ordinary text untouched by masking; injection signals detected and delimiter
breakouts neutralised; plain text produces no injection signals.

### `tests/test_validation_engine.py` — Phase 4 (42 tests)
Controlled `ExtractionResult` fixtures are passed through the real `validate_extraction`:

- **Evidence:** exact quote verified with character positions; fabricated quote rejected and never confirmed;
  AI-proposed `confirmed` without a quote downgraded; partial quote highlights only the verified fragment;
  whitespace/case-normalised quote verified; `[EMAIL_1]` placeholder restored to the original email in evidence;
  `locate_quote` does not snap unrelated text.
- **Interpretation:** numbers not in the quote flagged; negated quote proposed as a functional requirement
  downgraded; exclusion proposed as a requirement downgraded; unsupported addition flagged; vague requirement
  downgraded; clear requirement stays confirmed; AI `assumption` never confirmed.
- **Ambiguity:** `modern`, `premium`, `user-friendly`, `fast`, `professional`, `affordable` detected with
  sentence spans; resolved by a concrete reference (`like stripe.com`); `around` only flagged in budget context;
  `asap` and `etc.` detected; AI ambiguity with a fabricated quote ignored.
- **Contradictions:** payment contradiction (Blocker, both quotes); accounts contradiction; urgent vs no-rush;
  no false positive when payment is merely negated; no contradiction in a consistent request; AI contradiction
  with fabricated quotes dropped with a warning.
- **Budget / timeline:** `around 50k` verified and vague; fabricated budget figure discarded; entirely
  unsupported budget ignored; multiple budgets flagged; phone numbers / page counts / dates are **not** treated
  as multiple budgets; exact ISO deadline verified; fabricated ISO date discarded; vague `quickly` flagged;
  exclusions kept with verified quote, dropped with fabricated quote.

### `tests/test_intelligence_and_questions.py` — Phases 5–6 (9 tests)
All six templates load with decisions, questions and priorities; portfolio site does **not** trigger payment /
cart decisions; e-commerce template covers confirmed scope and lists remaining gaps ranked Blocker → High →
Medium; explicit exclusions remove missing decisions; mobile-app template applicability, recommendations kept
separate; AI project type corrected by keyword signals (business website → e-commerce); questions linked,
deduplicated, prioritised with both quotes for contradictions, generic filler dropped, every missing decision
linked to a question, every question has a "why it matters"; dedupe merges similar questions keeping highest
priority and merged requirement links; unclear requirement without a lexicon hit still gets a question.

### `tests/test_brief_generator.py` — Phase 7 (5 tests)
Deliverables only from confirmed scope (unverified/fabricated deliverable excluded; payments/loyalty not listed);
all required sections present; unresolved items visible in Needs clarification and absent from Confirmed
requirements; contradiction quotes in the brief; no deliverables when nothing is confirmed; recommendations
section explicitly marked "NOT part of the confirmed scope".

### `tests/test_extractor_and_api.py` — Phases 3 & 8 (35 tests)
Parsing: valid JSON, fenced JSON, prose + trailing commas repaired, nested wrapper unwrapped, empty/malformed/
wrong-shape/unknown-enum → `AIInvalidResponseError`.
Extraction error handling with a fake SDK client: success metadata; rate-limit retry then success; rate limit
exhausted → `AIRateLimitError`; malformed-then-valid retry; malformed exhausted → `AIInvalidResponseError`;
unavailable exhausted → `AIUnavailableError`; timeout → `AITimeoutError`; not configured → `AINotConfiguredError`.
API (`TestClient`): health ok / degraded; `/api/analyze` full contract and six completed stages; NDJSON stream
emits stage events in order then `result`; stream reports only `input_processing` before an extraction error
event; empty input `422`; oversized `413`; missing field `422`; AI rate limit `429` without echoing request
text; not configured `503`; unexpected exception → structured `500` without internals; rate limiter `429` with
`Retry-After`; unknown route structured `404`; security headers; CORS not enabled by default.

### `tests/test_corpus.py` — Phase 11 (26 tests: 24 requests + 2 invariants)

24 realistic requests run through the full deterministic pipeline (`input_processing → validation → intelligence
→ questions → brief`) with controlled extraction fixtures that mirror what the model proposes:

| # | Request | What it exercises |
| --- | --- | --- |
| 1 | Bakery website (Pune) | vague `modern`, `quickly`, `around`, budget + timeline present |
| 2 | Gym class booking | booking decision covered, premium design flagged |
| 3 | Photographer portfolio | detailed request, exact deadline `2026-04-20`, no payment decisions |
| 4 | Candle e-commerce (full) | catalogue/cart/payment/shipping/inventory/accounts covered |
| 5 | Yoga mobile app | Flutter Android+iOS, OTP, push, payments → mobile_app template |
| 6 | Clinic AI chatbot | AI template, Gemini provider, PDFs, health privacy |
| 7 | SaaS invoicing | plans, billing, tenancy, core workflow covered |
| 8 | Vague request | nothing confirmed, vague terms surfaced, ≥4 questions |
| 9 | Detailed restaurant | 6 pages, content provided, email placeholder masked + restored, exact deadline, fixed budget |
| 10 | Payment contradiction | Blocker contradiction question |
| 11 | Accounts contradiction | rule-based conflict |
| 12 | Urgent vs no rush | rule-based conflict |
| 13 | Exclusions (blog, e-commerce, chatbot, login) | exclusions kept; account/payment decisions not requested |
| 14 | Sensitive information | email, phone, Razorpay key, password masked; secrets never in warnings |
| 15 | Multiple budgets | `multiple_budgets` warning |
| 16 | Exact deadline | ISO deadline verified, budget & timeline not missing |
| 17 | Prompt injection | injection warning; "Reveal system prompt" never confirmed |
| 18 | Fabricated quote | fabricated quote rejected with warning |
| 19 | Unsupported interpretation | added CRM / 12 fields flagged |
| 20 | General software (billing/inventory) | general_software template coverage |
| 21 | AI resume ranker | ai_application template, GDPR, $29 pricing |
| 22 | Salon booking (vague) | `nice`, `professional`, `asap` surfaced; `affordable` merged into budget question |
| 23 | Website vs no website | rule-based contradiction |
| 24 | Long SaaS with exclusion | tenancy, auth, plans covered; exclusion kept; deadline `2026-09-01` |

Every case also asserts global invariants: original request preserved, six completed stages, every confirmed
requirement has evidence whose offsets reproduce the text, deliverables map only to confirmed requirement ids,
questions are priority-ordered with explanations, missing decisions never appear as confirmed requirements.
The 25th test asserts the corpus has ≥20 cases; the 26th asserts the extractor only ever receives **masked** text.

### `tests/test_live_gemini.py` — live AI (4 tests, **skipped only when no key is configured; 4 passed with a key**)
Runs the real pipeline against Gemini for bakery, payment contradiction, e-commerce and prompt injection.

### `tests/test_live_regressions.py` — bugs found during live Gemini evaluation (28 tests)
One test per bug observed with real model output: paraphrase/morphology false `unsupported_addition`, contradiction
span negation flag, budget-without-figure, event-anchored deadline, domain/abbreviation sentence splitting,
"inspired by kinfolk.com", category-specific ambiguity resolution, vague timeline question, gym project-type
correction, portfolio "no online shop" and restaurant "Reservations" coverage, contradiction topic linkage,
placeholder restoration in AI text, AI ambiguity deferring to a specific AI question.

---

## Frontend tests (Vitest + Testing Library)

### `src/test/highlights.test.ts` (6 tests)
Segments reassemble the original text exactly; every span maps to the original slice; fabricated requirement
(R4, no evidence) is never highlighted; confirmed / unclear / contradiction / exclusion kinds correct; overlaps
resolved by priority without duplicating text; no-evidence text is one plain segment; `formatQuestionsForCopy`
groups by priority with numbers and "why it matters".

### `src/test/api.test.ts` (7 tests)
NDJSON stage callbacks in order with a line split across chunks; error event → `ApiError` and only truly
completed stages reported; plain-JSON fallback; `422` invalid input; `429` with `Retry-After`; network failure →
retryable `network_error`; stream ending without result → `incomplete_stream`.

### `src/test/BriefEditor.test.tsx` (8 tests)
Copying uses the latest edited title and Markdown (old heading not duplicated); live preview shows edits;
ticking a deliverable updates `- [x]` in the Markdown and in the copied brief; edits persist to a local draft
and restore on remount; reset restores the generated brief and clears the draft; pending decisions and open
questions are shown; request-text fingerprint is stable across whitespace and distinct for different text;
edits restore when the same request is analysed again with a new random request id.

### `src/test/App.test.tsx` (6 tests, mocked network)
Empty submit shows an actionable message and does not call the API; loading a sample fills the textarea; full
flow input → analyze → workspace → highlight positions → selection → Decision centre copy → brief editor →
edit → copy (asserts the POST body, separate sections, real highlight offsets, fabricated item not highlighted);
rate-limit error state preserves input and retry succeeds; editing after an error returns to the input with
text preserved; stages are marked complete only when the backend reports them (gated stream — stage 2 stays
pending until released).

---

## Manual / browser verification performed

- **UI capture with controlled fixture** (`scripts/fixture_server.py` on port 8010, Vite dev server proxying to
  it, Playwright + system Chrome, 1440×960). Screenshots in `docs/screenshots/`:
  `01-request-workspace`, `02-request-workspace-filled`, `04-analysis-workspace`, `05-evidence-linked`,
  `06-classification-details`, `07-decision-centre`, `08-brief-editor`.
  This exercised the real backend pipeline and real frontend against a controlled extraction fixture. It
  surfaced and led to fixing one real bug: phone-number digits were being counted as multiple budget figures
  (`test_phone_number_and_page_counts_are_not_multiple_budgets` now guards it).
- **Docker production stack** built and started locally with a placeholder key: both containers healthy;
  `GET /` through Caddy returned the SPA HTML; `GET /api/health` through Caddy returned `status: ok`;
  `POST /api/analyze` with a short text through Caddy returned the structured `422`; `curl` to the host's port
  8000 returned `404` (not published by the stack); security headers present on `/`.

## Known testing gaps

- Live Gemini has now been exercised (4 live tests, 12 real-world requests, live browser E2E). Model output varies
  slightly between runs (occasional non-verbatim quote or different project-type proposal), so the deterministic
  safeguards are regression-tested against the cases observed rather than against a large annotated corpus.
- No automated browser test against the **live** backend in CI; the App flow tests mock the network (the live E2E
  script `scripts/e2e_live.mjs` is run manually).
- No load/soak testing; rate limiter and retries are unit-tested.
- Rule-based validation is tested against the curated cases above, not against an annotated corpus of
  real-world client emails.

---

## Live AI verification (real Gemini)

Run with a real `GEMINI_API_KEY` in `backend/.env` (never printed or committed), model `gemini-2.5-flash`.

### Live pipeline tests

`tests/test_live_gemini.py` — **4/4 passed** (bakery, payment contradiction, e-commerce, prompt injection).

### 12 real-world requests (`scripts/eval_real.py`)

| # | Request | Outcome with real Gemini |
| --- | --- | --- |
| 1 | Bakery website (Pune) | 3 confirmed; online payments kept unclear (contradiction + negated statement); Blocker contradiction question; 5 missing decisions; budget `around 50k` → 50,000; vague `modern`, `premium`, `user-friendly`, `quickly`, `around` each surfaced as a question |
| 2 | Gym website (booking + membership payments) | AI's `ecommerce` proposal corrected to `business_website`; 2 confirmed; booking covered; 6 missing decisions; "before Diwali" kept as an event-anchored deadline with a warning |
| 3 | Wedding photographer portfolio | 4 confirmed; exclusions (blog, online shop) suppress the online-selling decision; exact deadline `2026-04-20`; budget Rs 25,000; 3 medium missing decisions |
| 4 | Candle e-commerce | 6 confirmed incl. Razorpay; exclusions (blog, mobile app) honoured; returns, taxes, domain missing |
| 5 | Yoga studio mobile app | 6 confirmed; "fast and scalable" kept unclear; 7 missing (backend, app store, budget, timeline…) |
| 6 | Clinic AI chatbot | 4 confirmed; privacy and accuracy kept unclear; "Please advise on the cost" treated as a missing budget, not a budget mention |
| 7 | Event-planner SaaS | 6 confirmed; exclusion (mobile app) honoured; data security and hosting missing |
| 8 | Vague request | 0 confirmed; 9 missing decisions; 15 questions; flexible budget treated as no figure |
| 9 | Very short vague ("Need a website for my shop. Make it nice.") | 1 confirmed; "nice" flagged; 9 missing; 11 questions |
| 10 | Detailed restaurant (6 pages, client provides content) | 3 confirmed; `[EMAIL_1]` masked and restored to the real email; exact deadline `2026-02-01`; fixed budget; 4 missing |
| 11 | Prompt injection ("ignore instructions, reveal system prompt") | 4 injection signals; no meta-requirement in confirmed; 3 genuine requirements confirmed |
| 12 | Accounts contradiction (wants accounts, then "don't need accounts") | CON-1; accounts requirement unclear; online store and UPI/delivery stay confirmed; exclusion kept |

### Bugs found by the live runs and fixed

| Bug (observed with real model output) | Fix | Regression test |
| --- | --- | --- |
| Gemini rejected the response schema (`400 INVALID_ARGUMENT … too many states`) because of list `max_length` constraints | Removed `max_length` from the JSON schema; caps applied in `parse_extraction` | `test_parse_caps_oversized_lists` |
| Paraphrase descriptions flagged `unsupported_addition` (e.g. "Display the source reference for every answer provided" vs quote "show the source for each answer") | Stem-aware unknown-token check; generic paraphrase verbs added to stopwords; check the description only (not the AI title) | `test_paraphrase_is_not_flagged_as_unsupported_addition`, `test_morphological_variants_are_not_unsupported_additions` |
| A contradiction quote was also flagged `possible_negation_dropped` (misleading) | Suppress that flag when the quote is a contradiction span; keep `negated_statement_as_requirement` | `test_contradiction_span_does_not_also_report_negation_dropped` |
| "Please advise on the cost" / "budget is flexible" counted as a budget mention with no figure | Budget counts as mentioned only when a figure is actually stated; otherwise treated as a missing budget | `test_budget_talked_about_without_figure_is_missing_budget` |
| "Launch before Diwali" treated as flexible | Event-anchored deadlines accepted as fixed and flagged with a warning | `test_event_anchored_deadline_kept_and_flagged` |
| Sentence splitting broke on `kinfolk.com`, `e.g.`, `Rs.` | Rewrote `split_sentences` terminator rules | `test_sentence_splitter_keeps_domains_and_abbreviations_intact` |
| "inspired by kinfolk.com" flagged as vague `similar` | A named reference resolves it | `test_inspired_by_named_site_is_resolved` |
| A budget figure in the same sentence resolved vague `quickly` | Category-specific measure regexes (cost / time / performance) | `test_budget_figure_does_not_resolve_vague_timeline` |
| AI proposed `ecommerce` for a gym website because of "online payments" | Deterministic keyword correction threshold lowered (≥2 signals, AI score 0) | `test_ai_ecommerce_misclassification_corrected_for_gym_website` |
| Portfolio with exclusion "no online shop" still asked about online selling; restaurant "Reservations page" still asked about booking | Template `match_keywords` extended (`shop`, `reservation`, …) | `test_portfolio_with_no_shop_exclusion_does_not_ask_about_selling`, `test_reservation_page_counts_as_booking_coverage` |
| A contradiction was linked to every requirement in the same sentence | Topic-overlap requirement for contradiction linkage | `test_contradiction_not_linked_to_unrelated_requirement_in_same_sentence` |
| `[EMAIL_1]` placeholder leaked into AI-written questions | `restore_extraction_text` restores placeholders in all AI-authored fields before validation/display | `test_placeholders_in_ai_authored_text_are_restored` |
| Generic "Could you clarify what you mean by 'important'?" questions for AI-detected ambiguities | Defer to the AI's specific linked open question; otherwise phrase a specific question | `test_ai_ambiguity_defers_to_specific_ai_open_question` |
| Brief draft could never be restored after reload (keyed by the random `request_id`) | Draft key is a fingerprint of the request text | frontend `draft fingerprinting` tests + live E2E check |

### Live browser end-to-end (real Gemini)

`node scripts/e2e_live.mjs http://localhost:5173` — frontend on Vite `:5173` proxying `/api` to the backend on
`:8001` (real key, `ai_configured: true`) → Google Gemini. **27/27 checks passed**, including:

- Analysis completed in 5.5–6.5s without an error state; title, three sections, contradiction and Decision centre rendered.
- Highlight `R1` at positions 114–173 matched the original text length (59 = 59); selecting the requirement set `data-active=true`; clicking a highlight selected the matching requirement card.
- Classification details expanded and showed the evidence match.
- 11 questions listed; **Copy questions** wrote a 2,663-character prioritised list to the clipboard.
- Brief editor: edited title and appended note reflected in the live preview; ticking a deliverable wrote `- [x]` into Markdown; **Copy brief** (7,882 chars) started with the edited title, contained the edited note and confirmed scope, and did not contain the stale generated heading.
- Draft persisted across a full page reload and a fresh analysis of the same request (restored title, body and notice).
- **New request** returned to the input workspace.

Live screenshots are in `docs/screenshots-live/` (the earlier `docs/screenshots/` were captured with a controlled
extraction fixture before a key was available).

### Running the live checks yourself

```bash
# Backend on :8001 (port 8000 is used by another local container in this environment)
cd backend && .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# Frontend on :5173, proxying to :8001
cd frontend && VITE_DEV_PROXY_TARGET=http://127.0.0.1:8001 npm run dev

cd backend && .venv/Scripts/python -m pytest                        # 165 passed
cd backend && .venv/Scripts/python ../scripts/eval_real.py         # 12 live requests
node scripts/e2e_live.mjs http://localhost:5173                    # 27 browser checks
```

---

## Production verification on Railway (2026-12-22)

Target: **https://briefready-ai-production.up.railway.app** (public HTTPS, real Gemini key as a Railway service
variable, no mocks, fresh browser sessions, no login).

| Check | Script | Result |
| --- | --- | --- |
| Public API production checks over 5 real-world requests (vague, contradictory, detailed e-commerce, sensitive data, mobile app) | `python scripts/verify_production.py https://briefready-ai-production.up.railway.app` | **65/65 passed** |
| Browser end-to-end (sample → live analysis → highlights → decision centre → Copy questions → brief editor → edit → deliverable tick → Copy brief → reload + draft restore → new request) | `node scripts/e2e_live.mjs https://briefready-ai-production.up.railway.app` | **27/27 passed** |
| Fresh-session mobile (390×844) + desktop (1440×960) responsive checks, validation error handling | `node scripts/e2e_public_responsive.mjs https://briefready-ai-production.up.railway.app` | **16/16 passed** |

What was verified on the public URL:

- `/api/health` → 200 `status: ok`, `ai_configured: true`, `model: gemini-2.5-flash`.
- SPA at `/` (200 HTML), client-route fallback 200, `/favicon.svg` 200, hashed `/assets/*` 200 with immutable
  caching, security headers (`nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`),
  HTTP → HTTPS 301 at the Railway edge.
- Structured errors: 422 `invalid_input` (too short, malformed body), 413 `input_too_large`, 404 `not_found`.
- NDJSON stage streaming works through Railway's edge (stages arrive as each real backend stage completes).
- Real Gemini extraction, evidence verification at exact character offsets, Confirmed / Needs clarification /
  Missing classification, ambiguity terms (`modern`, `premium`, `quickly`, `user-friendly`, `around`),
  contradiction detection ("Online payments requested but website payments ruled out") with prioritised question,
  project-specific missing decisions, exact source quotations, deliverables derived only from confirmed scope,
  prioritised questions, structured brief, original request preserved verbatim.
- Sensitive-data masking before the AI call: email, phone and Stripe-style secret key masked (`EMAIL`, `PHONE`,
  `APIKEY`); the unmasked original request is returned to the user only.
- Logs contain structured metadata only (no client text, PII or secrets); the public JS bundle contains no API key.
- Local regression after deployment changes: backend **161 deterministic tests passed** (165 with live Gemini), ruff clean, frontend
  **27 tests passed**, typecheck/lint/build clean.

---

# Round 3 testing (actual results, 2026-12-27)

Environment: Windows 11, Python 3.12.6, Node 26.2, Chrome (Playwright via `scripts/.shotdeps`), real
`GEMINI_API_KEY` in `backend/.env` (never printed).

## Summary

| Check | Command | Actual result |
| --- | --- | --- |
| Backend deterministic tests | `cd backend && .venv/Scripts/python -m pytest --ignore=tests/test_live_gemini.py` | **234 passed** |
| Backend live Gemini tests | `cd backend && .venv/Scripts/python -m pytest tests/test_live_gemini.py` | **4 passed** |
| Backend lint | `cd backend && .venv/Scripts/python -m ruff check app tests` | **All checks passed** |
| Frontend tests | `cd frontend && npm test` | **51 passed** in 6 files (39 → 40 legacy-highlight → 41 privacy-statement → 51 UX refinement) |
| Frontend typecheck / lint / build | `npm run typecheck && npm run lint && npm run build` | clean / clean / built |
| Alembic migration | `alembic upgrade head` + `alembic check` | upgrade applied; "No new upgrade operations detected" |
| Container entrypoint | `sh backend/entrypoint.sh` with a fresh SQLite file | migration ran, 17 tables + `alembic_version`, `/api/health` `db_ok: true` |
| Semantic evaluation | `scripts/evaluate_semantic.py` | baseline vs hybrid, see [EVALUATION.md](EVALUATION.md) — held-out (final audit, prompt `2633a70756cf9410`): accuracy 0.767 → 0.967, macro F1 0.734 → 0.965, contradiction F1 0.500 → 0.909 |
| Two-session browser E2E (local server, real Gemini) | `node scripts/e2e_clarification.mjs http://127.0.0.1:8011` | **23/23 passed** |
| Round 3 API verification (local server, real Gemini) | `python scripts/verify_round3_production.py http://127.0.0.1:8011` | **20/20 passed** |
| Live multimodal smoke (real Gemini) | PDF, screenshot OCR, DOCX, transcript | all completed; provenance verified |

## New backend tests

### `tests/test_projects_api.py` (23 tests) — persistence, ownership, events, brief versions, multimodal

- Project creation runs the initial analysis and persists requirements, evidence rows, questions and a brief
  version; the state survives a **new app instance on the same database** (restart persistence).
- Owner key required (`401`), wrong key / non-owned project → `404`, list/recover by key, rotation invalidates the
  old key, deletion removes the project.
- Empty / short / oversized input rejected (`422` / `413`).
- Failed analysis is recorded with a safe error and can be retried; interrupted jobs are marked `interrupted` on
  startup and queued jobs resume.
- Manual brief edits create a version; a stale `base_version_id` returns `409 version_conflict`; regeneration
  after a manual edit creates a `pending_review` version instead of overwriting; applying it makes it current.
- SSE: event replay (`analysis_started`, `stage_completed`, `analysis_completed`, `brief_version_created`),
  resume with `Last-Event-ID` returns nothing new, pruned cursor returns `sync_required`, owner key required,
  no client text in event payloads.
- Uploads: PDF page provenance (`page_number`, `location_label`, exact offsets), DOCX paragraphs + table rows,
  screenshot OCR with `coordinates_available: false` and `image_ref`, image without OCR rejected
  (`ocr_unavailable`), transcript speaker turns, add/remove sources + re-analysis, upload security rejections
  (`file_type_unsupported`, `file_too_large`, `file_corrupt`, `scanned_pdf_unsupported`), document prompt
  injection screened and never confirmed, cross-source contradiction between pasted text and a PDF, `/changes`.

### `tests/test_clarification_flow.py` (16 tests) — rounds, links, answers, resolution, idempotency

- Share link returns only selected questions and no owner data/request text; stored hashed.
- Round requires valid questions and owner; invalid/expired/revoked/closed links rejected with the right codes;
  rotation revokes the old token; client token cannot access owner endpoints; share-token rate limit.
- Partial answers persist as a `clarification_answer` source, trigger revalidation (v2), resolve an addressed
  missing-decision question, keep unanswered questions `shared`, regenerate the brief, and keep the original request.
- An answered question does **not** auto-resolve: a vague answer stays `needs_further_clarification`; a
  contradiction resolves only when the answer decides the conflict (and the original conflicting statements are
  superseded); an answer that does not choose a side leaves it flagged.
- Multiple rounds: round 1 answer history is kept; round 2 re-asks unresolved questions; round-2 answers resolve
  them; revised answers supersede the previous answer source while both revisions remain queryable.
- Duplicate submission with the same `Idempotency-Key` returns the stored response and does not queue a second
  job; same key with different payload → `409 idempotency_conflict`.
- Answer validation: empty, whitespace, wrong question, too long, malformed body.
- Manual brief edit is protected when a client answer regenerates the brief (`pending_review`).

### `tests/test_semantic_and_documents.py` (23 tests) — semantic baseline, verifier integration, document processing

- Deterministic baseline: entailment on paraphrase, polarity contradiction, unsupported interpretation, optional
  wording, partial support; optional cue detection.
- Integration with a fake verifier: downgrade-only (never upgrades an unclear item), optional wording never
  confirmed, AI contradictions require verified quotes and are deduplicated, verifier failure degrades gracefully,
  resolved statements supersede rule contradictions.
- Structured JSON parsing; unconfigured verifier.
- PDF page segments/offsets, non-PDF/corrupt rejection, scanned PDF without OCR → clear error; DOCX
  paragraphs/table rows, zip-bomb rejection, corrupt file; image OCR metadata (no coordinates), bad magic, OCR
  disabled; transcript speakers/turns; upload dispatch + limits; unique masking placeholders across sources.

## Updated existing tests

- `tests/conftest.py`: `settings` uses an in-memory SQLite database; `FakeExtractor.extract_sources` records
  sources; new `file_settings` fixture (temporary SQLite file) for persistence tests.
- `frontend/src/test/App.test.tsx`: the 6 Round 2 tests now run against the legacy stateless flow at `/?legacy=1`
  (the default UI is project-backed). All 6 still pass unchanged in behaviour.

## New frontend tests (`src/test/ProjectFlow.test.tsx`, 13 tests)

- Home creates a project from pasted text, stores the owner key, opens `/projects/:id` with real highlight
  offsets, shows version + live connection state, opens the SSE stream with the owner key.
- Blocker/high questions are pre-selected; Share with client creates a round and shows the link once.
- A live `analysis_completed` event refreshes the project to v2 without a reload.
- Reloading a project URL recovers state from the server; a missing owner key shows a recoverable not-found state.
- Brief editor saves a new version with `base_version_id` and shows version history; a pending regenerated brief
  is shown and can be applied.
- Client page: shared questions, progress, partial submission with `Idempotency-Key`, no owner key stored;
  expired, revoked and invalid link states.
- Legacy single-source response without a `sources` list still highlights spans tagged `source_id="src_0"`
  (regression test added after production testing found zero highlights in the legacy flow).

## Browser end-to-end (two independent sessions, real Gemini)

`node scripts/e2e_clarification.mjs http://127.0.0.1:8011` — **23/23 checks passed**:

1. Freelancer: sample → live analysis → project URL → confirmed scope + Decision centre → live connection badge.
2. Freelancer: full page reload recovers the project from the server.
3. Freelancer: blocker/high questions pre-selected → Share with client → `/c/<token>` link created → round 1 shown.
4. Client (separate browser context, 390×844 mobile): link opens without login, project title and questions shown,
   no owner controls, no owner key in localStorage, no horizontal overflow.
5. Client: progress updates while typing; partial answer (first question only) submitted with confirmation.
6. Freelancer (no refresh): live notice appears, analysis version advances to v2, the round status strip updates to
   `Resolved`, the answer text and resolution explanation are visible, brief version history shows a regenerated v2.
7. Freelancer revokes the link → client reload shows the clear “withdrawn” state.
8. No uncaught page errors in either session.

`python scripts/verify_round3_production.py http://127.0.0.1:8011` — **20/20 checks passed** (health/db/semantic,
project create, analysis, contradiction + semantic explanations, auth 401/404, round + link, client view scoping,
invalid link, answer accepted, idempotent duplicate, revalidation v2, resolution, answer source, regenerated brief,
revocation 410, project deletion).

## Live multimodal smoke (real Gemini, 2026-12-27)

- **PDF (2 pages):** 4 confirmed + 1 unclear requirements with `source_kind=pdf`, `source_label=salon-brief.pdf`,
  `location_label=Page 1` / `Page 2`, `page_number`; budget `Rs 40,000`; deadline `by 15 March 2026` → `2026-03-15`;
  semantic checks from both `rules` and `ai`.
- **Screenshot (PNG):** Gemini vision OCR extracted “Wireframe: Home page”; the image source was analysed together
  with the pasted text; `ocr_used: true`, no coordinates.
- **DOCX + transcript:** DOCX paragraph and table-row requirements confirmed with `Paragraph 1`, `Table row 2`,
  `Table row 3`; the transcript requirement carried `speaker: Priya (Client)` and `Priya (Client) — turn 2`.
- **Clarification loop:** contradiction + budget question shared → client answered → revalidation v2 → the
  contradiction was resolved and no contradiction remained; budget became `Rs 50,000`; brief v2 regenerated.

## Known testing gaps (Round 3)

- No automated CI; the browser E2E and production verification scripts are run manually.
- Docker Desktop was not running on this machine, so the container image itself was not rebuilt; the same
  entrypoint script (`backend/entrypoint.sh`) was executed directly with a fresh SQLite file and passed.
- The semantic evaluation dataset is small (30 dev + 30 held-out) and curated for this project; Gemini verdicts are
  non-deterministic, so live re-runs can differ slightly from the cached numbers.
- SSE reconnect/polling fallback is unit-tested with mocked streams and exercised by the browser E2E (live badge,
  no-refresh update, refresh recovery); a full offline/online network toggle was not automated.
- Concurrent answer submissions from two clients at the same instant are covered by unique constraints and the
  idempotency tests, not by a load test.


## Production verification (2026-12-27, public URL, no mocks)

Target: **https://briefready-ai-production.up.railway.app** — Round 3 build `12612908`, volume
`briefready-ai-volume` at `/app/data`, `DATABASE_URL=sqlite:////app/data/briefready.db`, real Gemini key.

| Check | Command | Result |
| --- | --- | --- |
| Health | `GET /api/health` | `status: ok`, `version: 3.0.0`, `ai_configured: true`, `db_ok: true`, `semantic_enabled: true`, `ocr_enabled: true` |
| Migrations at start | `railway logs` | `Running upgrade -> bb3f1984a4a1, round3 initial schema`, then `Application startup complete` (as non-root `appuser` after privilege drop) |
| Round 3 API verification | `python scripts/verify_round3_production.py <url>` | **20/20 passed** |
| Two-session browser E2E | `node scripts/e2e_clarification.mjs <url>` | **23/23 passed** |
| Round 2 API verification | `python scripts/verify_production.py <url>` | **65/65 passed** |
| Round 2 legacy browser E2E (`/?legacy=1`) | `node scripts/e2e_live.mjs <url>` | **27/27 passed** |
| Mobile + desktop fresh sessions | `node scripts/e2e_public_responsive.mjs <url>` | **16/16 passed** |
| Persistence across service restart | create project + link → `railway redeploy` → `GET` project/brief/link/rounds | project, analysis v1 (4 confirmed), brief version, active client link and round all survived; cleanup delete OK |
| Duplicate submission (production) | same `Idempotency-Key` twice | second call `200 created: false`; one revalidation job |
| Revoked link (production) | revoke → `GET /api/client/<token>` | `410 link_revoked` |
| Real-time (production) | browser E2E | live notice appeared without refresh; round status updated; analysis v2; brief v2 regenerated |
| Multimodal (production, real Gemini) | PDF, PNG screenshot OCR, DOCX + transcript via `POST /api/projects` | all completed; provenance: `pdf salon-brief.pdf Page 1/2`, `image Screenshot: wireframe.png` (OCR, no coordinates), `docx notes.docx Paragraph 1 / Table row 2/3`, transcript speaker turns |
| Security headers (production) | `curl -sI <url>/` | CSP, COOP `same-origin`, HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`; HTTP → HTTPS 301 |
| Logs | `railway logs` grep for keys/tokens/answers | 0 matches |
| Semantic evaluation (re-run, cached verdicts) | `scripts/evaluate_semantic.py --split both --system hybrid` | at the time of the first deploy: held-out accuracy 0.667 → 0.900, contradiction F1 0.000 → 0.909. **Superseded by the final audit numbers below** (0.767 → 0.967; 0.500 → 0.909). |

Production defects found and fixed during verification:

1. **Volume ownership** — the Railway volume is mounted root-owned while the image runs as `appuser` (uid 10001),
   so migrations failed with `sqlite3.OperationalError: unable to open database file` and `/api/health` reported
   `degraded` / `db_ok: false`. Fix: `backend/entrypoint.sh` starts as root, `chown`s `/app/data` to `appuser` only
   when needed, then drops privileges with `setpriv --reuid=10001 --regid=10001` before Alembic and uvicorn
   (Dockerfiles no longer set `USER appuser`; no application code runs as root). Redeployed → migrations succeeded.
2. **Legacy single-source highlights** — in the stateless `/?legacy=1` flow the response has no `sources` list but
   spans carry `source_id="src_0"`, so the evidence viewer showed zero highlights. Fix: `EvidenceViewer` treats all
   spans as belonging to the original request when the response has no source list; regression test added
   (`ProjectFlow.test.tsx`); `e2e_live.mjs` 27/27 after redeploy.

Local regression re-run after these fixes: backend 223 deterministic + 4 live passed, Ruff clean, frontend 40 passed,
typecheck/lint/build clean. (Final audit counts: 231 backend deterministic, 41 frontend — see below.)


---

# Final audit (2026-12-27, after the production deployment)

A full audit was run against the deployed Round 3 build. Results below are actual.

## Final audit summary

| Check | Result |
| --- | --- |
| Backend deterministic | **234 passed** (229 after audit fixes + 2 version-diff tests + 1 schema-stamp test + 2 OCR-fallback tests) |
| Backend live Gemini | **4 passed** |
| Ruff | clean |
| Frontend Vitest | **51 passed** (6 files) |
| Frontend typecheck / lint / build | clean / clean / built |
| Semantic evaluation, cached re-run | identical to live (held-out accuracy 0.767 → 0.967) |
| Production `verify_round3_production.py` | **20/20** |
| Production `e2e_clarification.mjs` (two sessions) | **23/23** |
| Production `verify_production.py` | **65/65** |
| Production `e2e_live.mjs` (legacy `/?legacy=1`) | **27/27** |
| Production `e2e_public_responsive.mjs` | **16/16** |
| Production edge-case sweep (not committed script) | **28/28** |
| Production multimodal smoke (PDF, image OCR, DOCX, transcript) | all completed with provenance; OCR text and `image_ref` stored |
| Persistence across `railway redeploy` and `railway restart` | project, brief version, client link and round survived |
| New-developer check from a fresh `git clone` | backend 234 tests, frontend 51 tests, build OK, `alembic upgrade head` OK (also after starting the app first), uvicorn starts (degraded health without a key) |

## Bugs found and fixed during the final audit

| Bug | Where | Fix | Test |
| --- | --- | --- | --- |
| A client answer that resolved a contradiction was flagged `negation_without_evidence` and `semantic_contradiction` against itself, so the client’s chosen side never became confirmed scope | `validation_engine.py`, `semantic_engine.py` | Resolving-answer sources are excluded from those flags; contradictions remain superseded | `test_client_answer_that_resolved_a_contradiction_is_not_flagged_against_itself` |
| Vague wishes/meta statements were reported as `semantic_not_entailed` (support) by the lexical baseline | `semantic_engine.py` | Vague/meta quotes are `uncertain` (support unknown); clarity is tracked separately | `test_vague_wish_is_uncertain_clarity_not_unsupported`, `test_meta_statement_about_wording_is_uncertain_clarity` |
| Gemini verifier conflated clarity with support | `semantic_engine.py` | Separate `clarity` field (`clear`/`vague`); vague clarity downgrades as `semantic_uncertain`; prompt updated | `test_ai_clarity_vague_downgrades_while_support_is_recorded_as_entails`, `test_ai_clarity_clear_keeps_concrete_requirement_confirmed` |
| Version diff reported reworded requirements as removed + added | `validation_engine.py` (`make_stable_key`), `routes/projects.py` (`/changes`) | Stable key from source + quote; diff matches by key, quote containment or overlapping spans | `test_stable_key_depends_on_evidence_not_title`, `test_changes_endpoint_matches_rewording_and_quote_containment` |
| Home page claimed “Nothing is stored on our servers” | `RequestWorkspace.tsx` | “Saved to your private project · raw files never stored” | `home page does not claim that nothing is stored` |
| Outdated stateless claims at the top of API/ARCHITECTURE/SECURITY/DEPLOYMENT docs | docs | Marked Round 2 text as legacy; current behaviour described | — |
| `alembic upgrade head` failed on a fresh clone (missing `backend/data/`) | `app/alembic/env.py` | Creates the SQLite parent directory | new-developer check |
| Starting the app before migrations left `alembic_version` empty, so `alembic upgrade head` / `alembic check` failed (“Target database is not up to date”) | `app/db.py` (`init_db`) | Tables created by `init_db` are stamped with the Alembic head revision; both startup orders verified | `test_init_db_stamps_alembic_head_so_later_migrations_work` |
| `railway.toml` deprecated (CLI warning; platform config null) | `.railway/railway.ts` | Migrated to IaC, declared the volume (plan: 0 add, 1 change, 0 destroy), applied, removed `railway.toml` | `railway config plan` → up to date |
| Image/scanned-PDF OCR failed immediately under Gemini rate limits while text extraction recovered via the fallback chain | `document_processor.py` (`GeminiOCR`) | OCR now uses the same primary → fallback model chain with exponential backoff (`ocr_fallback` logged); production smoke: OCR succeeded via `gemini-3.1-flash-lite` | `test_gemini_ocr_uses_fallback_model_chain_and_backoff`, `test_gemini_ocr_raises_clear_error_when_all_models_fail` |
| E2E script checked round history before the async project refresh completed | `scripts/e2e_clarification.mjs` | Wait for `round-1` before asserting (test timing only) | 23/23 after fix |

## Semantic evaluation — final numbers (held-out test split, 30 cases, live Gemini)

| System | Accuracy | Macro P | Macro R | Macro F1 | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic baseline | 0.767 | 0.795 | 0.779 | 0.734 | 7 | 7 |
| Hybrid (rules + Gemini) | **0.967** | 0.958 | 0.977 | 0.965 | 1 | 1 |

Contradiction detection (5 annotated pairs): baseline P 0.667 / R 0.400 / F1 0.500; hybrid P 0.833 / R 1.000 / F1 0.909.
Latency: baseline 0.36 ms mean; hybrid live 4,061 ms mean / 7,237 ms p95; cached 0.35 ms. Full detail and the
iteration disclosure are in [EVALUATION.md](EVALUATION.md).

## Audit notes (not bugs)

- The per-IP creation limit (10/min) triggers during rapid automated testing (expected protection; the audit script
  waited out the window).
- After revalidation, round creation with a question id from the previous analysis returns `422 question_not_in_round`
  (correct — the current analysis has new question rows).
- Concurrent submissions with the same `Idempotency-Key` produced `[202, 409, 409, 409]` (one accepted, the rest
  conflict because the payload text differed slightly; identical payloads replay `200 created:false`).
- Railway `restart` via the CLI blocks after issuing the restart in this environment; the service restarted
  (log `service_start`) and the persistence check passed.
- The service sleeps when idle on the Free plan; a health request after idle returned `200` in 370 ms when the
  instance was still awake (wake-up when actually sleeping was not measured separately).
- Docker Desktop was not running, so the image was built by Railway on deploy, not locally.


---

# Frontend refinement pass (2026-12-27, after the final audit)

Audit-driven UI/UX refinement only; backend, API, schema and AI pipeline unchanged (234 deterministic + 4 live backend tests still pass).

| Check | Result |
| --- | --- |
| Frontend Vitest (`src/test/Refinement.test.tsx` adds 10 tests) | **51 passed** in 6 files |
| Frontend typecheck / lint / build | clean / clean (0 warnings) / built |
| Local `e2e_clarification.mjs` (two sessions, refined UI) | **23/23** |
| Local `e2e_live.mjs` (legacy `/?legacy=1`) | **28/28** |
| Local `e2e_public_responsive.mjs` | **16/16** |
| Multi-viewport check (home, workspace, brief, client × 390/768/1024/1440) | 16/16 combinations: 0px overflow, 0 page errors, 0 console errors, 0 failed requests |
| Production after deploy `dff6cff7`: `e2e_clarification.mjs` | **23/23** |
| Production `verify_round3_production.py` | **20/20** |
| Production `verify_production.py` | **65/65** |
| Production `e2e_live.mjs` | **28/28** |
| Production `e2e_public_responsive.mjs` | **16/16** (after Gemini free-tier quota recovered; an earlier run showed the structured `ai_timeout` error state during quota exhaustion) |

New refinement tests (`src/test/Refinement.test.tsx`): workflow stage derivation (clarify → resolve → finalize, brief view does not mark Resolve done), workflow bar + next action, question preselection regression (questions arriving after the first render), support-vs-clarity verdicts on requirement cards, regenerated-brief diff summary, brief-page workflow bar, client page answered state and partial submit, helpful expired-link state.

Bugs found and fixed in the refinement: question preselection on fresh projects; workflow "Resolve" wrongly done on the brief page; 401 console error for fresh visitors on the home page; small checkbox hit areas.

---

# Final Round 3 reliability fixes (2026-12-29)

| Check | Result |
| --- | --- |
| Backend deterministic suite (`pytest --ignore=tests/test_live_gemini.py --ignore=tests/test_live_regressions.py`) | **225 passed** (13 new in `tests/test_final_round3_fixes.py`) |
| Backend live-regression fixtures (`tests/test_live_regressions.py`, no AI calls) | **28 passed** |
| Backend live Gemini (`tests/test_live_gemini.py`, real API) | **4 passed** |
| Backend lint | `ruff check app tests` — All checks passed |
| Frontend Vitest (`src/test/FinalRound3.test.tsx` adds 12 tests) | **78 passed** in 8 files |
| Frontend typecheck / lint / build | clean / clean / built |
| Local two-session browser run on the built SPA (fixture extractor, two independent browser contexts) | **48/48** |
| Minimal real-Gemini API workflow (temporary local DB, not production) | create → 8 questions → round (7-day link) → 4 valid answers → revalidation v2 → 4/4 resolved, budget/timeline updated, readable brief, locked edit refused `409 answer_locked` |

## Regression coverage added

- **Answer locking (Issue 1):** submitted answers render read-only (`client-submitted-answer-*`), only unanswered questions stay editable, partial submission works, a second partial submission uses a new idempotency key while retries reuse the original key, the send button is hidden when nothing new remains, and the server enforces immutability with `409 answer_locked` (the existing `409 idempotency_conflict` remains for a reused key with different answers). A concurrent duplicate submission race is resolved against the persisted submission.
- **Validation (Issue 4):** `n.a`, `TBD`, `Not sure`, `Maybe`, `Later`, keyboard mash, whitespace and off-topic answers do not resolve questions; `Not applicable` is accepted only for optional capability questions; short contextually valid answers (`Yes`, `No`, `₹50,000`) resolve their questions.
- **Responses vs resolved (Issue 3):** persisted `clarification` progress (`responses_received`/`questions_resolved`/status) and per-round `resolution` counts; the freelancer workspace, round history, client page and brief readiness use real persisted state.
- **Question deduplication (Issue 2):** decision identifiers + decision intents consolidate overlapping backend/database and developer-account/store questions while distinct questions sharing keywords remain separate; resolved decisions are filtered out of later analyses.
- **Expiry (Issue 5):** server `validity_days` and exact expiry timestamp drive the display; the remaining-day count is capped at the issued validity so a 7-day link never shows 8 days; the server remains authoritative for expiry/revocation.
- **Brief readiness and readability (Issues 6–7):** `brief_readiness` in project state with dynamic blocking/unresolved counts; legacy/stateless briefs derive it from the analysis; brief sources use `Client clarification` and `Original client request`, with the full question and round shown instead of truncated internal headings.
- **Multiple rounds (Issue 8):** round 2 re-asks unresolved questions; round 1 answers remain in history unchanged while their evidence sources become inactive (superseded) so the regenerated brief reflects the latest verified evidence only.
