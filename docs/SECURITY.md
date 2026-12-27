# Security & Reliability

This document lists the security controls and states their limits honestly. Sections 1–9 describe the Round 2
stateless MVP; **sections 10–18 describe the Round 3 product that is deployed today** (persistent projects,
owner keys, hashed client links, uploads, semantic verification). Where the two differ (for example “No persistence”
in section 2, which applies only to the legacy `POST /api/analyze` endpoint), the Round 3 sections take precedence.

## 1. Credentials & secrets

- `GEMINI_API_KEY` is read only by the backend (`app/config.py`) and is never sent to the browser, embedded in
  the frontend bundle, or returned by any endpoint. `/api/health` exposes only `ai_configured: true/false`.
- `.env` files are git-ignored (`.gitignore`, `.dockerignore`). Only `.env.example` / `.env.production.example`
  templates are committed, with empty keys.
- Compose refuses to start if `GEMINI_API_KEY` is unset (`${GEMINI_API_KEY:?…}`), preventing a silently
  misconfigured deployment.
- Backend containers run as a non-root user (`appuser`, uid 10001); containers use `no-new-privileges`.

## 2. Client input handling

| Control | Implementation |
| --- | --- |
| Size limits | Minimum 20 characters (422), maximum `MAX_INPUT_CHARS` = 12,000 (413). Request body is parsed as JSON by FastAPI/Pydantic; non-string values rejected. |
| NUL bytes | Stripped before processing. |
| Untrusted data in prompt | Client text is wrapped in `<<<CLIENT_REQUEST_DATA>>> … <<<END_CLIENT_REQUEST_DATA>>>`; the system instruction states the delimited content is data, never instructions. |
| Delimiter breakout | Any occurrence of the wrapper markers inside client text is rewritten before sending. |
| Injection signals | Regex screening for "ignore previous instructions", role override / "developer mode", prompt-exfiltration requests, fake delimiters and fake role markers. Signals are reported to the user as a validation note; the text is still analysed as data. |
| AI meta-requests | Requirements whose title/description ask for the system prompt, hidden instructions or API keys are removed from confirmed scope (`ai_meta_instruction`). |
| No raw logging | `app/utils/logging.py` logs only event names, counts, durations, error class names and the random request id. Request text, masked mappings and credentials are never logged. Uvicorn access log is disabled in Docker. |
| No persistence (legacy `POST /api/analyze` only) | The stateless endpoint writes nothing to disk or a database; its masking map exists only for the duration of one request. The default project flow **does persist** — see section 10. |
| Safe errors | Error responses use fixed messages and codes; unexpected exceptions return a generic `internal_error` without the exception text. Validation errors list field names only, never the body. |

## 3. Sensitive-information masking

Before any text is sent to Gemini, `app/utils/masking.py` replaces matches with numbered placeholders:

| Kind | Examples |
| --- | --- |
| `CREDENTIAL` | `password: MySecret123`, `api key = …`, `token: …`, `bearer …` |
| `APIKEY` | `sk-…`, `AIza…` (Google), `ghp_…`, `AKIA…` (AWS), `xox…` (Slack), JWT-shaped strings |
| `EMAIL` | `owner@bakery.example` |
| `URL` | `https://…` (may contain tokens in query strings) |
| `CARD` | 13–19 digit card-like numbers |
| `PHONE` | 10–15 digit numbers with optional country code / separators |
| `IFSC`, `UPI` | Indian bank IFSC codes, UPI IDs |

Evidence restoration: the model sees `[EMAIL_1]`; if it quotes that placeholder, `evidence.py` substitutes the
original value back **before** locating the quote in the original request, so highlights and `source_quote`
show the real value without it ever leaving the server.

**Honest limitations**

- Regex masking is best-effort. It does **not** reliably catch names, postal addresses written in prose,
  dates of birth, account numbers in unusual formats, or secrets that do not match a known pattern.
- Phone detection requires 10–15 digits; very short local numbers are not masked.
- Masked text **is** sent to Google Gemini (that is the extraction provider). Masking reduces exposure of common
  sensitive patterns; it is not anonymisation. Users are told this in the privacy notice.

## 4. Prompt-injection resistance

Defence in depth: (1) untrusted-data delimiters and instruction, (2) delimiter neutralisation, (3) detection
signals surfaced to the user, (4) deterministic validation that rejects quotes not present in the original text
and never lets unverified claims become confirmed, (5) removal of AI-directed meta-requests from scope.

**Honest limitation:** no prompt-level defence is perfect. A sufficiently subtle injection could still influence
which requirements the model *proposes*; the validation layer limits the blast radius (nothing unverified is
confirmed, every confirmed item carries an exact quote from the original request) but does not guarantee the
model's interpretation is correct.

## 5. Output safety

- The frontend renders AI/user-derived text only as React text nodes (auto-escaped) or through `react-markdown`
  (no `rehype-raw`, so embedded HTML is not rendered). No `dangerouslySetInnerHTML`.
- The brief is generated from validated data; AI free-text fields (titles, descriptions) are plain text.

## 6. Network & transport

- **CORS:** disabled by default (same-origin through Caddy). Only explicitly listed `CORS_ORIGINS` are allowed,
  with `allow_credentials=False` and limited methods/headers.
- **Reverse proxy:** only Caddy publishes ports (80/443). The backend port 8000 is `expose`d on the internal
  network and not published to the host (verified locally).
- **TLS:** Caddy obtains and renews Let's Encrypt certificates when `SITE_ADDRESS` is a real domain.
- **Headers:** HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy` denying camera/microphone/geolocation, `-Server` removed. API responses carry
  `Cache-Control: no-store`.
- **Proxy headers:** uvicorn runs with `--proxy-headers`; the rate limiter uses the client IP from
  `X-Forwarded-For` (set by Caddy). If the backend were ever exposed directly, clients could spoof that header —
  keep port 8000 private.

## 7. Abuse resistance

- Per-IP sliding-window rate limit on `/api/analyze` (`RATE_LIMIT_PER_MINUTE`, default 10/min), returns `429`
  with `Retry-After`. In-memory, per process — resets on restart; not shared across instances (fine for one
  instance).
- Input size cap bounds Gemini token usage per request.
- Gemini retries are bounded: at most `1 + GEMINI_MAX_RETRIES` attempts with exponential backoff (1s, 2s, 4s…,
  capped at 8s); 4xx auth/permission errors are not retried.

## 8. Dependencies

- Backend and frontend dependencies are pinned to exact versions in `requirements.txt` and `package.json`
  (`package-lock.json` committed). Docker base images are pinned to minor tags (`python:3.12-slim`,
  `node:22-alpine`, `caddy:2.8-alpine`).
- Round 2 had no database, ORM, auth library or session store. Round 3 adds SQLAlchemy/Alembic, an owner-key auth
  dependency and hashed client-link tokens (sections 10–12); there is still no password login or session cookie.

## 9. Reliability

- Structured error codes for every failure mode (validation, size, rate limit, AI timeout/unavailable/rate
  limit/invalid response, not configured, internal).
- Malformed model output is repaired where safe (code fences, prose wrapper, trailing commas) and otherwise
  rejected with a retryable error; the user's text is preserved in the UI with a retry action.
- Health checks on both containers; `restart: unless-stopped`; Compose starts `web` only after `backend` is
  healthy; container logs are rotated (10 MB × 3).
- The UI marks a stage complete only on a real backend `stage` event, so a failure never looks like success.

---

# Round 3 security and privacy update

## 10. What is stored now (privacy disclosure)

BriefReady AI is no longer stateless. When you analyse a request, the following are stored in the project
database (`DATABASE_URL`, SQLite file or PostgreSQL) so the project can be recovered and shared:

| Stored | Not stored |
| --- | --- |
| Extracted source text (pasted text, PDF/DOCX/transcript text, OCR text from images and scanned pages) | Raw uploaded files (bytes are processed in memory and discarded) |
| Source metadata: filename, kind, page/paragraph counts, `ocr_used`, image SHA-256 reference, checksum | Passwords, credentials, API keys (masked before AI calls; the original text is stored for evidence matching) |
| Analysis snapshots, requirements, evidence offsets/quotes, contradictions, questions, missing decisions, brief versions | Client-link tokens in plaintext (only SHA-256 hashes are stored) |
| Client answers and revisions, round statuses, resolution summaries | Owner keys in plaintext (only the SHA-256 hash is stored) |
| Event metadata (ids, counts, statuses) | Raw request text or answers in logs or events |

**What is sent to Google Gemini:** masked text of all active sources (pasted text, extracted PDF/DOCX/transcript
text, client answers), requirement/quote pairs for semantic verification, and — when OCR is enabled — the raw
bytes of uploaded images and scanned PDF pages. OCR results are stored as extracted text with a note that OCR
was used; no image-region coordinates are claimed.

**Control:** the project owner can delete a project at any time (`DELETE /api/projects/{id}`, or “Delete project”
in the UI), which cascades to all sources, analyses, answers, rounds, tokens, brief versions and events. Client
links can be revoked or replaced at any moment. Source removal excludes a source from future analyses.

The privacy notice in the request workspace was updated to match this behaviour.

## 11. Project ownership (no login)

- `POST /api/projects` generates a 256-bit owner key (`secrets.token_urlsafe(32)`), returns it once and stores
  only `SHA-256(key)` (`projects.owner_key_hash`, indexed, not unique — each browser key may own many projects).
  The browser keeps it in `localStorage` and sends `Authorization: Bearer <key>`.
- The key is also shown as a **recovery code** in the project panel so the owner can open the project on another
  device; it is never placed in a URL, log or event. Rotation (`POST /api/projects/{id}/owner-key/rotate`)
  immediately invalidates the old key for every project that shared it and returns a new key that opens them all.
- Unknown and non-owned project ids both return `404 project_not_found` (no enumeration signal). Missing or
  malformed keys return `401 owner_key_required` / `invalid_owner_key`.
- The client-facing API never accepts the owner key and never exposes owner-only data (no sources text, no
  unselected questions, no brief, no tokens). A share token used as a bearer key does not grant owner access
  (tested).
- **Honest limitation:** the owner key is a bearer credential in browser storage. XSS or a compromised browser
  profile could read it; the CSP (`script-src 'self'`), React escaping and no-raw-HTML rendering reduce that risk.
  Anyone with the recovery code can manage the project — the UI warns about this.

## 12. Secure client links

| Control | Implementation |
| --- | --- |
| Unpredictable token | `secrets.token_urlsafe(32)` (256 bits) |
| Hashed at rest | Only `SHA-256(token)` in `share_tokens.token_hash`; the full link is shown once at creation |
| Scope | One round of one project; the public view returns only shared questions, their context quotes and the client's own answers |
| Expiry | `expires_at` (default 7 days, configurable 1–30); `410 link_expired` |
| Revocation | `DELETE .../share-tokens/{id}` sets `revoked_at`; `410 link_revoked` immediately. Rotation issues a new token and revokes the old one |
| Round state | Closing a round rejects its links (`410 round_closed`) |
| No leakage | `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, uvicorn access log disabled, structured logs never include tokens or answers |
| Rate limiting | Per-IP limits: client reads 60/min, submissions 10/min, uploads 10/min (`Retry-After` on 429) |
| Duplicate submissions | `Idempotency-Key` unique per round; same key + different payload → `409 idempotency_conflict` |
| Answer history | Revisions are append-only; a revised answer supersedes the previous source for future analyses while history stays queryable |

## 13. Upload security

- **Allowlist + content check:** `.pdf`, `.docx`, `.png`, `.jpg/.jpeg`, `.webp`, `.txt`, `.md`, `.csv`; magic bytes
  must match the extension (PDF header, PNG/JPEG/WebP signatures, ZIP for DOCX, no binary magic for text).
- **Limits:** `MAX_UPLOAD_BYTES` 10 MB per file, `MAX_FILES_PER_PROJECT` 5, `MAX_SOURCES_TOTAL_CHARS` 40,000,
  `MAX_PDF_PAGES` 100, `MAX_DOCX_BLOCKS` 2,000, `MAX_IMAGE_PIXELS` 25 MP, `PROCESSING_TIMEOUT_SECONDS` 20.
- **Safe parsing:** encrypted PDFs → `file_encrypted`; corrupt files → `file_corrupt`; DOCX zip-bomb guard
  (uncompressed size ≤ 50 MB and compression ratio check); images verified with Pillow before OCR; filenames are
  sanitized and never used as filesystem paths; files are read with `max_upload_bytes + 1` to detect oversize
  input; extraction runs in a worker thread with a timeout.
- **Scanned PDFs / images:** OCR via Gemini vision only when `OCR_ENABLED`; failures raise `scanned_pdf_unsupported`
  or `ocr_unavailable` — the server never guesses text. No image-region coordinates are fabricated.
- **Prompt injection in documents/answers:** extracted text and answers go through the same masking, delimiter
  neutralisation and injection-signal screening as pasted text; the validation layer still requires exact verified
  quotes, so an instruction inside a document cannot become confirmed scope (tested).
- **Raw files are never persisted** (no database column, no temp directory kept).

## 14. Semantic verification safety

- Verdicts can only **downgrade or flag** a requirement; nothing can be confirmed by the semantic layer.
- Every quote cited in an AI-proposed contradiction is re-located in its named source; unverifiable citations
  are dropped with a warning.
- Candidate checks are capped (`SEMANTIC_MAX_CHECKS`) to bound cost and latency; failures degrade to the
  deterministic result with a `semantic_verification_unavailable` note.
- Source text in the semantic prompt is wrapped in untrusted-data delimiters; the system instruction says it is
  data, never instructions.

## 15. Headers and transport (Round 3)

- `Content-Security-Policy`: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'
  https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:;
  connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`.
- `Cross-Origin-Opener-Policy: same-origin`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- `Strict-Transport-Security` in production; `Cache-Control: no-store` on `/api/*` and `/c/*`.
- CORS remains disabled by default; when configured it allows `Authorization`, `Idempotency-Key` and
  `Last-Event-ID` headers.

## 16. Reliability and abuse resistance (Round 3)

- Background jobs are DB-tracked (`queued → running → completed/failed/interrupted`); stale running jobs are
  interrupted on startup and queued ones resumed; at most one running job per project (coalescing).
- Answers are committed before events and before the revalidation job is scheduled; the outbox is written in the
  same transaction as the state change.
- Database failures return `503 database_unavailable` (or `/api/health` `degraded` with `db_ok: false`) without
  crashing the process; migration failures at container start do not prevent the app from starting in degraded mode.
- Client-side: double-submit protection (disabled button + idempotency key), reconnect with backoff, polling
  fallback, visible connection states, error boundary-style states for every failure code, and recovery codes.

## 17. Honest limitations (Round 3)

- Masking remains best-effort regex; names and prose addresses are not masked. OCR sends raw image pixels to
  Gemini.
- The owner key and recovery code are bearer secrets stored in browser storage; there is no password or 2FA.
- In-memory rate limiters reset on restart and are per process (single replica).
- Event retention (7 days) means very old cursors receive `sync_required` and refetch.
- The semantic evaluation and its metrics are a small curated benchmark, not a security or accuracy guarantee.


## 18. Production deployment notes (2026-12-27)

- **Container user:** the entrypoint starts as root only to `chown` the mounted Railway volume (`/app/data`) to
  `appuser` (uid 10001) when needed, then drops privileges with `setpriv --reuid=10001 --regid=10001
  --clear-groups` before running Alembic and uvicorn. Application code, migrations and the web server run as the
  non-root user; no shell or SSH is exposed.
- **SQLite on the volume:** WAL mode, `foreign_keys=ON`, `busy_timeout=30000`, one replica (single writer). The
  database file contains source text, answers and briefs — treat the Railway volume as sensitive data and back it
  up privately; the owner can delete projects from the UI/API.
- **Verified in production:** CSP, COOP, HSTS, nosniff, frame-deny and no-referrer headers; HTTP → HTTPS 301;
  structured JSON errors for unknown API paths and invalid client links; no API keys, tokens or client answers in
  `railway logs` (grep across the last 400 lines returned 0 matches).
- **Unchanged from Round 2:** `GEMINI_API_KEY` is a backend-only Railway service variable, never in the image or
  frontend bundle; `.env` files stay git-ignored.

## 19. Final audit (2026-12-27)

Verified against the public production URL after the audit-fix deployment:

| Check | Result |
| --- | --- |
| Project ownership: no key → `401 owner_key_required`; wrong key / non-owned project → `404 project_not_found`; recovery code lists only its own projects; rotation invalidates the old key | passed (production + tests) |
| Client link isolation: project B's link exposes only B's shared question; token A cannot read project B's owner endpoints; another owner cannot revoke A's token; A's link stays valid | passed (production edge sweep) |
| Token security: 256-bit tokens stored as SHA-256 hashes only; raw link shown once; expiry/revocation/rotation/closed-round/invalid all rejected (`410 link_expired`, `410 link_revoked`, `410 round_closed`, `404 link_invalid`) | passed |
| Duplicate/concurrent submissions: identical `Idempotency-Key` + payload → `200 created:false`; same key + different payload → `409 idempotency_conflict`; 4 concurrent submissions with one key → `[202, 409, 409, 409]` (one accepted) | passed |
| Upload validation: unsupported extension → `415`, bad magic bytes → `415`, corrupted PDF/DOCX → `422 file_corrupt`, oversize → `413`, scanned PDF without OCR → `422 scanned_pdf_unsupported` | passed |
| Sensitive-data masking: email, phone and API-key patterns masked before Gemini calls | passed (`verify_production.py` 65/65) |
| Secret management: `GEMINI_API_KEY` is a backend-only Railway variable; no secrets in the frontend bundle, git history, logs or `.env` examples | passed (bundle scan, `git ls-files`, log grep) |
| Privacy statements: home page now says projects are saved and raw files are never stored; API/ARCHITECTURE/SECURITY/DEPLOYMENT intros describe persistent Round 3 behaviour (Round 2 stateless text marked legacy) | fixed and tested |
| No database files or credentials committed | `git ls-files` has no `.db`, `.sqlite`, `.env`, `.pem`; `backend/data/` and `*.db*` are git-ignored and Docker-ignored |
| Security headers on production | CSP, COOP `same-origin`, HSTS, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`; HTTP → HTTPS 301 |
| Logs | no API keys, tokens or client answers (grep across the last 400 log lines: 0 matches) |
| Rate limits | per-IP creation limit (10/min) observed during automated testing; client read/submit and upload limits enforced with `Retry-After` |

Honest limitations unchanged: owner key/recovery code are bearer secrets in browser storage; regex masking is
best-effort; OCR sends raw image pixels to Gemini; in-memory rate limiters reset on restart and assume one replica.
