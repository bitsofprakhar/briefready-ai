# Security & Reliability

This document lists the controls implemented in the Round 2 MVP and states their limits honestly.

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
| No persistence | Nothing is written to disk or a database. The masking map exists only for the duration of one request. |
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
- No database, ORM, auth library or session store is present, which removes whole classes of risk.

## 9. Reliability

- Structured error codes for every failure mode (validation, size, rate limit, AI timeout/unavailable/rate
  limit/invalid response, not configured, internal).
- Malformed model output is repaired where safe (code fences, prose wrapper, trailing commas) and otherwise
  rejected with a retryable error; the user's text is preserved in the UI with a retry action.
- Health checks on both containers; `restart: unless-stopped`; Compose starts `web` only after `backend` is
  healthy; container logs are rotated (10 MB × 3).
- The UI marks a stage complete only on a real backend `stage` event, so a failure never looks like success.
