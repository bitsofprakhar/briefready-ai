# API Reference

Base URL: same origin as the web app (`/api/...`). In development Vite proxies `/api` to `http://127.0.0.1:8000`.
Interactive OpenAPI docs: `/api/docs` (schema at `/api/openapi.json`).

No authentication. No cookies. Requests are processed in memory and not stored.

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
