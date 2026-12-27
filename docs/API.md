# API Reference

Base URL: same origin as the web app (`/api/...`). In development Vite proxies `/api` to `http://127.0.0.1:8000`.
Interactive OpenAPI docs: `/api/docs` (schema at `/api/openapi.json`).

**Round 3 (current behaviour):** projects, sources (extracted text), analyses, answers, rounds and brief versions are
stored persistently and accessed with an anonymous owner key (`Authorization: Bearer <owner_key>`) or a
round-scoped client link token. Raw uploaded files are never stored. See “Round 3 API additions” below.

**Legacy stateless endpoint (Round 2):** `POST /api/analyze` requires no authentication, sets no cookies, and its
request is processed in memory without being stored.

---

## `GET /api/health`

```bash
curl http://localhost/api/health
```

```json
{
  "status": "ok",
  "service": "briefready-ai",
  "version": "2.0.0",
  "ai_configured": true,
  "model": "gemini-2.5-flash",
  "max_input_chars": 12000,
  "rate_limit_per_minute": 10
}
```

`status` is `"ok"` when `GEMINI_API_KEY` is configured, otherwise `"degraded"` (the process is healthy but
analysis will return `503 ai_not_configured`).

---

## `POST /api/analyze`

### Request

```bash
curl -X POST http://localhost/api/analyze \
  -H "Content-Type: application/json" \
  -H "Accept: application/json" \
  -d '{"text":"I need a modern website for my bakery with a menu and a contact form. Budget around 50k."}'
```

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `text` | string | yes | The unstructured client request. 20–`MAX_INPUT_CHARS` characters after trimming. |

### Response `200` — `AnalysisResponse`

```jsonc
{
  "request_id": "a1b2c3d4e5f6",
  "original_request": "…exact input…",
  "project": {
    "title": "Bakery Website",
    "project_type": "business_website",          // template key used
    "project_type_label": "Business website",
    "project_type_reason": "Matches Business website signals (4 category indicators).",
    "objective": "…", "objective_verified": true, "summary": "…",
    "template_key": "business_website", "template_name": "Business website"
  },
  "confirmed_requirements": [
    {
      "id": "R1", "title": "Menu page", "description": "Show the bakery menu",
      "category": "functional",
      "proposed_classification": "confirmed",     // what the AI proposed
      "final_classification": "confirmed",        // what validation decided
      "source_quote": "with a menu",
      "quote_status": "verified",                 // verified | normalized | partial | fabricated | absent
      "evidence": [{ "start": 47, "end": 59, "text": "with a menu" }],
      "constraints": [],
      "rationale": "…",                           // AI rationale
      "classification_reasons": ["Exact source quote found in the request."],
      "is_inferred": false,
      "ambiguity_terms": [],
      "review_flags": []                          // e.g. vague_wording, unsupported_addition, quote_fabricated
    }
  ],
  "unclear_requirements": [ /* same shape */ ],
  "missing_decisions": [
    {
      "id": "MD-1", "key": "budget_range", "title": "Budget range", "category": "commerce",
      "description": "No budget, price range or cost ceiling is stated in the request.",
      "why_it_matters": "…", "priority": "high",          // blocker | high | medium
      "suggested_question": "What budget range have you set aside for this project, and what must be included within it?",
      "related_requirement_ids": [], "source": "validation"   // template | validation
    }
  ],
  "contradictions": [
    {
      "id": "CON-1", "title": "Online payments requested but website payments ruled out",
      "description": "…", "quote_a": "I want online payments", "quote_b": "customers should not pay through the website",
      "evidence_a": { "start": 155, "end": 178, "text": "I want online payments" },
      "evidence_b": { "start": 196, "end": 245, "text": "customers should not pay through the website" },
      "severity": "blocker", "related_requirement_ids": ["R4"], "detected_by": "rules"  // rules | ai
    }
  ],
  "exclusions": [ { "id": "EX-1", "title": "Blog", "description": "", "source_quote": "We don't need a blog", "quote_status": "verified", "evidence": [ … ] } ],
  "deliverables": [ { "id": "D-1", "title": "Online menu", "description": "…", "included": true, "source_requirement_ids": ["R1"], "note": "" } ],
  "recommendations": [ { "id": "REC-1", "title": "Privacy-friendly analytics", "description": "…", "category": "recommendation", "priority": "medium", "rationale": "…", "related_decision_id": "" } ],
  "questions": [
    {
      "id": "Q-1", "priority": "blocker",                     // blocker | high | medium
      "kind": "contradiction",                                 // contradiction | missing_decision | unclear_requirement | open_question
      "question": "Should customers complete payments through the website, or only submit orders …?",
      "why_it_matters": "…",
      "related_requirement_ids": ["R4"],
      "related_decision_id": "",
      "source_quotes": ["I want online payments", "customers should not pay through the website"]
    }
  ],
  "design_preferences": [ { "aspect": "visual_style", "value": "warm minimal", "source_quote": "…", "quote_status": "verified" } ],
  "budget": {
    "mentioned": true, "amount_text": "around 50k", "amount_min": 50000, "amount_max": 50000,
    "currency": "INR", "is_flexible": false, "notes": "", "source_quote": "Budget is around 50k",
    "quote_status": "verified", "evidence": [ … ], "review_notes": []
  },
  "timeline": {
    "mentioned": true, "deadline_text": "quickly", "deadline_iso": "", "duration_text": "",
    "is_fixed": false, "notes": "", "source_quote": "need it quickly", "quote_status": "verified",
    "evidence": [ … ], "review_notes": []
  },
  "integrations": [ { "id": "INT-1", "name": "Razorpay", "purpose": "Payments", "source_quote": "…", "quote_status": "verified", "evidence": [ … ] } ],
  "constraints":   [ { "id": "C-1", "title": "…", "description": "…", "source_quote": "…", "quote_status": "verified", "evidence": [ … ] } ],
  "brief": { "title": "Bakery Website", "markdown": "# Bakery Website\n\n…" },
  "validation_warnings": [ { "code": "quote_fabricated", "message": "Requirement R8: source quote was not found …", "severity": "error", "related_id": "R8" } ],
  "stages": [ { "stage": "input_processing", "label": "Understanding the request", "status": "completed", "duration_ms": 1.2, "detail": "…" } ],
  "input_stats": { "characters": 210, "words": 38, "masked_total": 2, "masked_counts": { "EMAIL": 1, "PHONE": 1 }, "injection_signals": 0 },
  "extraction_meta": { "model": "gemini-2.5-flash", "attempts": 1, "duration_ms": 4210.5, "repaired_json": false }
}
```

Notes:

- `evidence[].start/end` are character offsets into `original_request` (always the original, never the masked text).
  For `quote_status: "partial"`, `evidence[0]` covers only the verified fragment.
- `deliverables` are derived only from `confirmed_requirements`. `recommendations` are explicitly **not** scope.
- `missing_decisions` have no evidence — they are decisions the request never addressed.

### Streaming progress (`Accept: application/x-ndjson`)

```bash
curl -N -X POST http://localhost/api/analyze \
  -H "Content-Type: application/json" -H "Accept: application/x-ndjson" \
  -d '{"text":"I need a simple portfolio website with a gallery and a contact form."}'
```

```
{"type":"stage","stage":{"stage":"input_processing","label":"Understanding the request","status":"completed","duration_ms":0.8,"detail":"…"}}
{"type":"stage","stage":{"stage":"ai_extraction","label":"Extracting requirements","status":"completed","duration_ms":3810.2,"detail":"6 candidate requirement(s) proposed by gemini-2.5-flash"}}
… (evidence_validation, requirement_intelligence, question_generation, brief_generation)
{"type":"result","data":{ …AnalysisResponse… }}
```

or on failure:

```
{"type":"stage", …}                       // only stages that truly completed
{"type":"error","error":{"code":"ai_rate_limited","message":"…","retryable":true,"details":{}}}
```

A stage event is emitted only after that stage returns successfully. If `ai_extraction` fails, only
`input_processing` is reported.

### Error responses

All errors: `{"error": {"code": string, "message": string, "retryable": boolean, "details": object}}`

| HTTP | `code` | `retryable` | Cause |
| --- | --- | --- | --- |
| 422 | `invalid_input` | false | Missing/non-string `text`, empty, whitespace-only, or < `MIN_INPUT_CHARS` |
| 413 | `input_too_large` | false | `text` longer than `MAX_INPUT_CHARS` |
| 429 | `rate_limited` | true | Per-IP limit (`details.retry_after`, `Retry-After` header) |
| 429 | `ai_rate_limited` | true | Gemini quota / rate limit after retries |
| 502 | `ai_extraction_failed` | true | Gemini call failed (auth/config errors are not retried) |
| 502 | `ai_invalid_response` | true | Model output was empty, malformed or failed schema validation after retries |
| 503 | `ai_not_configured` | false | `GEMINI_API_KEY` not set on the server |
| 503 | `ai_unavailable` | true | Gemini 5xx / unavailable after retries |
| 504 | `ai_timeout` | true | Gemini timed out after retries |
| 500 | `internal_error` | false | Unexpected error; internals are never included |
| 404 | `not_found` | false | Unknown endpoint |

Responses include `Cache-Control: no-store`; error bodies never echo the submitted request text.

### Rate limits

`RATE_LIMIT_PER_MINUTE` requests per client IP per 60-second sliding window (in-memory, resets on restart).
Behind Caddy the client IP is taken from `X-Forwarded-For`.

---

# Round 3 API additions

Base: same origin. Owner-scoped endpoints require `Authorization: Bearer <owner_key>` (returned once by
`POST /api/projects`; the browser reuses it on later creates, so one owner key can own many projects). Unknown
or non-owned projects return `404 project_not_found`. Public client endpoints
are token-scoped and never accept the owner key. All responses carry `Cache-Control: no-store`; errors use the
same `{"error": {code, message, retryable, details}}` shape.

## Health (extended)

`GET /api/health` keeps the Round 2 fields and adds `version: "3.0.0"`, `persistence_configured`, `db_ok`,
`semantic_enabled`, `ocr_enabled`. `status` is `degraded` when the AI key is missing **or** the database ping fails.

## Projects

### `POST /api/projects`

JSON `{ "text": "..." }` or `multipart/form-data` with `text` (optional when files are present), one or more
`files` parts, and optional `transcript_kind=transcript` (forces transcript parsing for uploaded text files).
Limits: text 20–`MAX_INPUT_CHARS`; files ≤ 10 MB, ≤ 5 per project, combined extracted text ≤ 40,000 chars.

Returns `200` with the full project state plus `owner_key` (shown once — store it). The first analysis is queued;
poll `GET /api/projects/{id}` or stream `/events`.

Errors: `422 invalid_input`, `413 input_too_large` / `file_too_large` / `payload_too_large`,
`415 file_type_unsupported`, `422 file_corrupt` / `file_encrypted` / `scanned_pdf_unsupported` / `ocr_unavailable` /
`too_many_files` / `processing_timeout`, `429 rate_limited`.

### `GET /api/projects/{id}` — project state

```jsonc
{
  "project": { "id": "…", "title": "Bakery Website", "project_type": "business_website", "version": 3,
               "current_analysis_id": "…", "current_brief_version_id": "…", "created_at": "…", "updated_at": "…" },
  "analysis_id": "…", "analysis_status": "completed",   // none | queued | running | completed | failed | interrupted
  "analysis_version": 2, "analysis_error": null,
  "analysis": { /* AnalysisResponse (Round 2 fields + sources[], analysis_version, clarification_context,
                   Requirement.semantic_checks[] ({relation: entails|contradicts|not_entailed|uncertain, optional,
                   confidence, explanation, method: rules|ai}; support and clarity are separate: vague wording is
                   reported as relation=uncertain + flag semantic_uncertain, never semantic_not_entailed),
                   Requirement.stable_key (sha1 of source + quote), EvidenceSpan provenance fields,
                   Contradiction.source_a_id/source_b_id/source_a_label/source_b_label, detected_by: rules|ai|both|semantic */ },
  "sources": [ { "id": "…", "kind": "pdf", "label": "brief.pdf", "char_count": 1200, "status": "active",
                 "meta": { "page_count": 2, "ocr_used": false }, "created_at": "…" } ],
  "questions": [ { "id": "…", "question_key": "…", "priority": "blocker", "kind": "contradiction",
                   "question": "…", "why_it_matters": "…", "related_requirement_ids": ["R4"], "related_decision_key": "",
                   "source_quotes": [], "status": "resolved", "round_id": "…", "round_number": 1,
                   "resolution_summary": "…", "answer_text": "…" } ],
  "rounds": [ { "id": "…", "round_number": 1, "status": "open", "context_message": "…", "created_at": "…",
                "questions": [ { "id": "…", "question_id": "…", "status": "shared", "answer_text": "", "resolution_summary": "" } ],
                "share_tokens": [ { "id": "…", "active": true, "expires_at": "…", "revoked_at": null, "use_count": 3 } ] } ],
  "brief_versions": [ { "id": "…", "version_number": 2, "title": "…", "source": "regenerated", "status": "current" } ],
  "current_brief": { "id": "…", "version_number": 2, "source": "regenerated", "status": "current", "markdown": "…" },
  "pending_brief": null,
  "share_tokens": [ { "id": "…", "round_id": "…", "active": true } ]
}
```

Question statuses: `pending` (not shared), `shared`, `answered`, `under_review`, `resolved`,
`needs_further_clarification`, `withdrawn`.

### Other project endpoints

| Method & path | Body / notes |
| --- | --- |
| `GET /api/projects` | `{ projects: [{id, title, project_type, status, updated_at, created_at, source_count, confirmed_count, question_count}] }` for the owner key. |
| `POST /api/projects/recover` | Bearer = recovery code → `{ projects: [...] }` or `404 project_not_found`. |
| `DELETE /api/projects/{id}` | `{ deleted: true }` — removes all project data (cascade). |
| `POST /api/projects/{id}/owner-key/rotate` | `{ owner_key }` (new key; old key stops working; applies to every project that shared the key). |
| `POST /api/projects/{id}/sources` | JSON `{text}` or multipart `text` + `files` → `{ sources: [...] }`. |
| `DELETE /api/projects/{id}/sources/{source_id}` | `{ removed: true }` (soft-removes; excluded from analysis). |
| `POST /api/projects/{id}/analyses` | `202 { analysis_id, status }`; coalesces if one is queued/running (`coalesced: true`). |
| `GET /api/projects/{id}/briefs` | `{ versions: [...] }` newest first. |
| `GET /api/projects/{id}/briefs/{version_id}` | Version with `markdown`. |
| `PATCH /api/projects/{id}/brief` | `{ base_version_id, title, markdown }` → new `manual_edit` version; `409 version_conflict` with `details.current_version_id` if the base is stale. |
| `POST /api/projects/{id}/briefs/{version_id}/apply` | Makes a `pending_review` version current. |
| `GET /api/projects/{id}/changes` | `{ from_version, to_version, added[], removed[], changed[], new_contradictions }` between the two latest completed analyses. Requirements are matched by evidence key (`stable_key` = source + quote), quote containment or overlapping evidence spans, so a reworded title is not reported as removed + added. |

## Clarification rounds and links

### `POST /api/projects/{id}/rounds`

```json
{ "question_ids": ["…"], "expires_in_days": 7, "context_message": "Please confirm these details." }
```

Returns `201`:

```jsonc
{ "id": "…", "round_number": 1, "status": "open", "questions": [ … ],
  "share_tokens": [ { "id": "…", "active": true, "expires_at": "…" } ],
  "share_url": "https://<host>/c/<token>", "share_path": "/c/<token>", "token": "<raw token — shown once>" }
```

`expires_in_days` defaults to `SHARE_TOKEN_DEFAULT_EXPIRY_DAYS` and is clamped to `SHARE_TOKEN_MAX_EXPIRY_DAYS`.
Errors: `422 invalid_input`, `422 question_not_in_round`.

### Token lifecycle

- `DELETE /api/projects/{id}/share-tokens/{token_id}` → revoked token metadata (`revoked_at` set). Immediate effect.
- `POST /api/projects/{id}/share-tokens/{token_id}/rotate` → `201` with a new `share_url`/`share_path`; the old token is revoked.
- `POST /api/projects/{id}/rounds/{round_id}/close` → round status `closed` (links stop working).

## Events (SSE)

`GET /api/projects/{id}/events` — `text/event-stream`; query `after=<event id>` or header `Last-Event-ID` to resume;
`once=true` returns the available batch and closes.

```
id: 42
event: analysis_completed
data: {"id":42,"type":"analysis_completed","project_id":"…","round_id":null,"payload":{"version":2,"confirmed":2,"questions":10,"brief_version":2,"brief_status":"current"},"created_at":"…"}
```

Event types: `analysis_started`, `stage_completed` (`payload.stage` = StageReport), `analysis_completed`,
`analysis_failed`, `answer_received`, `questions_updated`, `round_updated`, `brief_version_created`,
`share_token_revoked`, `project_updated`, and `sync_required` (cursor older than the retained window).
Payloads carry ids, counts and statuses only — never client text or answers.

## Public client endpoints

### `GET /api/client/{token}`

```jsonc
{ "project_title": "Bakery Website", "round_number": 1, "status": "open", "context_message": "…",
  "expires_at": "…",
  "questions": [ { "question_id": "…", "status": "shared", "priority": "blocker", "kind": "contradiction",
                   "question": "…", "why_it_matters": "…", "context_quotes": ["…"], "answer_text": "",
                   "resolution_summary": "" } ],
  "progress": { "answered": 0, "total": 2 } }
```

Only the shared questions of this round are returned (sorted blocker → high → medium). Errors:
`404 link_invalid`, `410 link_expired`, `410 link_revoked`, `410 round_closed`, `429 rate_limited`.

### `POST /api/client/{token}/answers`

Header `Idempotency-Key: <uuid>` (recommended). Body:

```json
{ "answers": [ { "question_id": "…", "answer_text": "Customers only submit orders and pay outside the website." } ] }
```

Returns `202` on first acceptance:

```jsonc
{ "submission": { "accepted_question_ids": ["…"], "round_id": "…", "round_number": 1, "analysis_id": "…", "status": "accepted" },
  "round": { /* the updated client view */ }, "created": true }
```

- Same `Idempotency-Key` + same payload → `200` with the stored response and `created: false` (no second job).
- Same key + different payload → `409 idempotency_conflict`.
- Errors: `422 answer_required` (no non-empty answers), `422 question_not_in_round`, `422 invalid_input`
  (answer longer than `MAX_ANSWER_CHARS`), `410 link_*`, `429 rate_limited` (`Retry-After`).

Answers are persisted as `clarification_answer` sources; a new answer for an already-answered question creates
a new revision and marks the previous source `removed` (kept in history).

## New error codes

`owner_key_required` (401), `invalid_owner_key` (401), `project_not_found` (404), `link_invalid` (404),
`link_expired` (410), `link_revoked` (410), `round_closed` (410), `question_not_in_round` (422),
`answer_required` (422), `idempotency_conflict` (409), `version_conflict` (409), `analysis_in_progress` (409),
`file_type_unsupported` (415), `file_too_large` (413), `payload_too_large` (413), `too_many_files` (422),
`file_corrupt` (422), `file_encrypted` (422), `scanned_pdf_unsupported` (422), `processing_timeout` (422),
`ocr_unavailable` (422), `database_unavailable` (503).
