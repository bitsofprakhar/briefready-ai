# Deployment Guide — Railway (production) + local Docker Compose

**Live production URL:** <https://briefready-ai-production.up.railway.app>
**Repository:** <https://github.com/bitsofprakhar/briefready-ai>

BriefReady AI runs on **Railway** as a **single service**: one container serves the FastAPI backend
(`/api/*`) and the built React SPA on the same origin over Railway-provided HTTPS. No Caddy and no separate web
service. **Round 3 (deployed 2026-12-27):** a Railway volume `briefready-ai-volume` is mounted at `/app/data` with
SQLite (`DATABASE_URL=sqlite:////app/data/briefready.db`); the container runs Alembic migrations at start. Sections
1–7 below describe the Round 2 stateless deployment; the “Round 3 deployment update” at the end is the current
runbook.

```
Public user ── HTTPS (443) ──► Railway edge (TLS, *.up.railway.app)
                                     │  HTTP → container :$PORT
                                     ▼
                         Single container (Dockerfile at repo root)
                           ├── FastAPI /api/*        (backend, port from $PORT)
                           ├── React bundle (/assets, index.html)  ← built in stage 1
                           └──► Google Gemini API (egress, HTTPS)
```

> The earlier AWS EC2 plan was abandoned because the new AWS account stayed blocked in
> `NOT_STARTED` free-plan activation. Nothing is provisioned on AWS.

---

## 1. What is deployed

| Piece | Where | Notes |
| --- | --- | --- |
| Image | Root `Dockerfile` (multi-stage) | Stage 1: `node:22-alpine` builds the Vite bundle. Stage 2: `python:3.12-slim` installs `backend/requirements.txt`, copies `backend/app` and the bundle to `/app/frontend_dist`. Runs as non-root `appuser`. |
| Frontend + API | Same container, same origin | `FRONTEND_DIST_DIR=/app/frontend_dist` makes FastAPI serve the SPA with client-route fallback; `/api/*` routes take precedence and unknown `/api/*` paths still return the structured JSON 404. |
| Port | Dynamic `$PORT` | Railway injects `PORT` (8080). Start command: `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=* --no-access-log`. |
| Health check | `GET /api/health` | Configured as the Railway healthcheck path (120 s window). |
| Region | Southeast Asia (Singapore) | Closest Railway region to India; `railway scale southeast-asia=1`. |
| Domain | `briefready-ai-production.up.railway.app` | Railway-generated `*.up.railway.app` domain, trusted HTTPS, HTTP → HTTPS 301 at the edge. No custom domain, no DuckDNS. |
| Config as code | `.railway/railway.ts` (IaC) | Builder `DOCKERFILE`, dockerfile `Dockerfile`, healthcheck `/api/health` (120 s), 1 replica, `ON_FAILURE` restarts, sleep when idle, and the volume `briefready-ai-volume` (asia-southeast1-eqsg3a, 500 MB) mounted at `/app/data`. Variables are unmanaged (set as service variables). The old `railway.toml` was retired on 2026-12-27 after `railway config apply` stored the settings on the platform. |
| Secrets | Railway service variables | `GEMINI_API_KEY` is set as a service variable (backend-only, never baked into the image or frontend bundle). |

## 2. Railway project layout

- Workspace: `bitsofprakhar's Projects` — **Free plan** ($0/month, no credit card, $5 free usage per month,
  1 project, 3 services per project, 1 vCPU / 0.5 GB RAM per service).
- Project: `briefready-ai`
- Environment: `production`
- Service: `briefready-ai`

### Service variables

| Variable | Value |
| --- | --- |
| `GEMINI_API_KEY` | *(secret — set from the local `.env`, never committed)* |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` |
| `MAX_INPUT_CHARS` | `12000` |
| `GEMINI_TIMEOUT_SECONDS` | `45` |
| `GEMINI_MAX_RETRIES` | `2` |
| `GEMINI_THINKING_BUDGET` | `0` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `APP_ENV` | `production` |
| `CORS_ORIGINS` | *(empty — same origin)* |
| `FRONTEND_DIST_DIR` | `/app/frontend_dist` |

Railway injects `PORT`, `RAILWAY_PUBLIC_DOMAIN`, etc. automatically.

## 3. Deploying / redeploying

Prerequisites: Railway CLI (`npm install -g @railway/cli`) and `railway login` (browser OAuth).

```bash
# From the repository root (already linked to project briefready-ai / service briefready-ai)
railway status
railway up --detach --message "Describe the change"
railway deployment list            # wait for status SUCCESS
railway logs -n 50                 # structured metadata logs only (no client text)
```

Or connect the GitHub repository for auto-deploy on push:

```bash
railway service source connect --repo bitsofprakhar/briefready-ai --branch main --service briefready-ai
```

> **Windows / Git Bash note:** when setting variables with the CLI, prefix commands with
> `MSYS_NO_PATHCONV=1` so values like `/app/frontend_dist` are not rewritten to `C:/Program Files/Git/...`.

### Useful operations

```bash
railway status                          # project + service status
railway deployment list                 # deployment history
railway logs -n 100                     # runtime logs
railway logs -b -n 100                  # build logs
railway metrics --since 6h              # CPU / memory / network / HTTP
railway usage                           # current usage and estimated bill
railway variable list --service briefready-ai
railway domain list --service briefready-ai
railway domain status <domain-id>       # certificate / DNS sync status
railway restart                         # restart without rebuilding
railway redeploy                        # redeploy the latest image
```

## 4. Verification (production)

```bash
URL=https://briefready-ai-production.up.railway.app
curl -s $URL/api/health                                   # {"status":"ok","ai_configured":true,...}
curl -sI $URL/ | head -20                                 # 200 HTML, no-cache, security headers
curl -s -o /dev/null -w "%{http_code}\n" $URL/favicon.svg # 200
curl -s -o /dev/null -w "%{http_code} -> %{redirect_url}\n" http://briefready-ai-production.up.railway.app/
                                                          # 301 -> https://...
```

Automated production checks (run against the public URL, no mocks):

```bash
python scripts/verify_production.py https://briefready-ai-production.up.railway.app
node scripts/e2e_live.mjs https://briefready-ai-production.up.railway.app
node scripts/e2e_public_responsive.mjs https://briefready-ai-production.up.railway.app
```

- `verify_production.py` — 5 real-world requests (vague, contradictory, detailed e-commerce, sensitive
  data, mobile app) through the public API: evidence verification at exact offsets, no unsupported item in
  confirmed scope, deliverables from confirmed scope only, contradictions, ambiguities, masking, budget/timeline.
- `e2e_live.mjs` — 27-check browser E2E (sample → analysis → highlights → decision centre → copy questions →
  brief editor → edit → tick deliverable → copy brief → reload/draft restore → new request).
- `e2e_public_responsive.mjs` — fresh sessions with no login on mobile (390×844) and desktop (1440×960):
  no horizontal overflow, validation error preserves input, live analysis, all three classification sections,
  highlights, decision centre, brief editor, no console page errors. Screenshots go to `docs/screenshots-production/`.

## 5. Spending controls and costs

Railway usage-based pricing (Hobby/Free rates, per minute):

| Resource | Rate |
| --- | --- |
| Memory | $0.000231 / GB / min (≈ $10 / GB / month) |
| CPU | $0.000463 / vCPU / min (≈ $20 / vCPU / month) |
| Egress | $0.05 / GB |

- **Plan:** Free — $0/month, $5 of free usage each monthly billing period, **no payment method attached**.
- **Soft limit:** $5 workspace email alert (hard limit minimum on Railway is $10; no card is attached, so
  charges cannot accrue beyond the free allowance).
- **Idle behaviour:** Free-plan services sleep when idle (`sleepApplication = true` required by the plan)
  and wake automatically on the next request (a few seconds cold start).

**Measured on the live service (first ~5.5 hours, including all production tests):** usage **$0.0010**
(CPU $0.00013, memory $0.00084, egress $0.00003); average memory ≈ 101 MB (max 174 MB of the 524 MB limit),
average CPU < 0.01 vCPU (max 0.04 vCPU). At always-awake rates (~0.12 GB RAM + ~0.01 vCPU) that is roughly
**$0.04–0.05/day**; with idle sleeping it is lower still (observed ≈ **$0.004/day** including a long idle
period). The $5 monthly free allowance comfortably covers the hackathon judging period.

## 6. Stopping the deployment after the hackathon

Pick one (least destructive first):

1. **Pause the service** (keeps the project and domain): `railway down` removes the latest deployment;
   to bring it back, `railway up` or `railway redeploy`. Or in the Railway dashboard: service → Settings →
   remove the deployment / set replicas to 0.
2. **Delete the service/project** (stops all usage immediately and permanently):
   `railway delete` (project-level) or Railway dashboard → project `briefready-ai` → Settings → Delete Project.
3. **Remove the public domain only:** `railway domain delete dc9e6d3c-8846-468d-935f-3396516b3d7b`
   (service keeps running privately until stopped).

Round 2 was stateless (no volumes, no database), so deleting the project lost nothing except the deployed copy.
**Round 3 stores project data on the Railway volume** — back up `/app/data/briefready.db` before deleting or
recreating the project/service, or the persistent projects and client answers are lost.

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Root URL returns JSON 404 | `FRONTEND_DIST_DIR` wrong/missing (e.g. mangled by Git Bash path conversion) | `MSYS_NO_PATHCONV=1 railway variable set FRONTEND_DIST_DIR=/app/frontend_dist --service briefready-ai` |
| `/api/health` shows `ai_configured: false` | `GEMINI_API_KEY` missing on the service | `printf '%s' "$KEY" \| railway variable set GEMINI_API_KEY --stdin --service briefready-ai` |
| Build fails at `npm ci` | `frontend/package-lock.json` out of sync | Run `npm install` locally, commit the lockfile |
| Healthcheck fails on boot | App not binding `0.0.0.0:$PORT` | Keep the Dockerfile `CMD` using `${PORT:-8000}`; check `railway logs` |
| `429 ai_rate_limited` | Gemini free-tier quota or provider demand spike | Automatic fallback chain tries `GEMINI_FALLBACK_MODELS`; wait and retry |
| `503 ai_unavailable` | All Gemini models temporarily unavailable | Retry; check `railway logs` for `ai_extraction_attempt_failed` |
| First request slow after idle | Free-plan app sleeping | Expected cold start (a few seconds); subsequent requests are fast |
| 422/413 from `/api/analyze` | Input under 20 chars / over 12,000 chars | Expected validation behaviour |

---

## Local production stack (alternative, Docker Compose + Caddy)

The original two-container stack remains in the repository for local production verification:
`backend/Dockerfile` (FastAPI, internal port 8000) + `frontend/Dockerfile` (Caddy serving `/srv` and
reverse-proxying `/api/*`), wired by `docker-compose.yml` and `deployment/Caddyfile`.

```bash
cp .env.production.example .env     # set GEMINI_API_KEY
docker compose up -d --build
docker compose ps                   # both containers should be "healthy"
curl http://localhost/api/health
```

`SITE_ADDRESS` in `.env` controls Caddy: `http://localhost` for local verification or a real hostname for
automatic Let's Encrypt HTTPS. The single-service Railway image does not use Caddy or `SITE_ADDRESS`.

---

# Round 3 deployment update — persistence, migrations, rollback

> **Status on 2026-12-27 (deployed):** Option A was approved and executed. Volume `briefready-ai-volume`
> (500 MB) is attached at `/app/data` to the existing service; `DATABASE_URL=sqlite:////app/data/briefready.db`,
> `PUBLIC_BASE_URL=https://briefready-ai-production.up.railway.app`, `SEMANTIC_VERIFICATION_ENABLED=true`,
> `OCR_ENABLED=true`. Deployed with `railway up` (deployment `12612908` SUCCESS); migrations ran at start
> (`Running upgrade -> bb3f1984a4a1`); health `status: ok`, `version: 3.0.0`, `db_ok: true`. No new service, no plan
> change, same public domain. Production verification: `verify_round3_production.py` 20/20,
> `e2e_clarification.mjs` 23/23, `verify_production.py` 65/65, `e2e_live.mjs` 27/27, `e2e_public_responsive.mjs`
> 16/16, persistence across a `railway redeploy` verified. Usage after deployment and tests: **$0.0070**
> (estimated $0.0133), soft limit $5. See `docs/TESTING.md` “Production verification” for the full list and the two
> production defects fixed during the deploy (volume ownership; legacy single-source highlights).

## R3.1 What changed in the image

- `Dockerfile` (root, Railway single service): installs the new dependencies, copies `alembic.ini` and
  `backend/entrypoint.sh`, creates `/app/data`, and starts the container with `sh ./entrypoint.sh`.
- `backend/entrypoint.sh`: starts as root **only** to make the mounted data directory writable by `appuser`
  (uid 10001; Railway mounts volumes root-owned — without this, SQLite fails with “unable to open database file”),
  then drops privileges with `setpriv --reuid=10001 --regid=10001 --clear-groups` (fallback `su appuser`) and runs
  `python -m alembic upgrade head` with up to 10 attempts (2 s apart), then `exec uvicorn ... --port ${PORT:-8000}`.
  If migrations still fail, the app starts anyway and `/api/health` reports `db_ok: false` instead of crash-looping.
  The Dockerfiles no longer set `USER appuser`; no application code runs as root.
- `backend/Dockerfile` (local Compose): same entrypoint.
- `docker-compose.yml`: adds `DATABASE_URL` (default `sqlite:////app/data/briefready.db`), `SEMANTIC_VERIFICATION_ENABLED`,
  `OCR_ENABLED` and the named volume `briefready_data` mounted at `/app/data`.
- **Configuration is now infrastructure as code** (`.railway/railway.ts`, generated with `railway config migrate`
  and corrected to declare the existing volume, then applied with `railway config apply`; the plan was
  “0 to add, 1 to change, 0 to destroy” and the volume was preserved). The deprecated `railway.toml` was removed;
  the CLI deprecation warning is gone. `railway config plan` reports the configuration is up to date.
  - Reproduce locally: `npm install` (root `package.json` pins the `railway` IaC SDK) then `railway config plan`.
  - **Do not** run `railway config apply` without first running `railway config plan` and confirming the plan does
    not touch the volume: the volume is declared in `.railway/railway.ts` so a plan keeps it attached.

## R3.2 Persistence options on Railway (choose before deploying)

| Option | What to do | Extra services | Estimated cost / constraints |
| --- | --- | --- | --- |
| **A. SQLite on a Railway volume attached to the existing service** (recommended first step) | Attach a volume mounted at `/app/data` to service `briefready-ai`; keep `DATABASE_URL=sqlite:////app/data/briefready.db` (default). | None (volume only) | Volume storage is billed per GB (well under $1/month at this size); app usage unchanged from Round 2 ($0.0058 in the current period). Fits the Free plan's single project/service; no card. Single writer — matches the 1-replica deployment. |
| **B. Railway managed PostgreSQL** | Provision a PostgreSQL service in the same project and set `DATABASE_URL=postgresql+psycopg://...` on `briefready-ai` (use the internal connection URL). | Second service + its volume | Adds ~0.15–0.3 GB RAM and a little CPU/storage; estimated $0.10–$1.70/month depending on sleep — within the $5 monthly free allowance, no card. Verify the Free plan allows the database service before creating it. |
| C. No volume | Deploy as-is | None | **Not recommended:** the SQLite file lives in the container filesystem and is lost on every redeploy/restart. |

Both A and B work with the same code and migrations; switching later is a `DATABASE_URL` change plus a fresh
analysis of existing projects (there is no automatic data migration from SQLite to PostgreSQL).

### How to attach a volume (option A) — exact steps

```bash
# From the repository root (CLI linked to project briefready-ai / service briefready-ai)
# Railway's CLI syntax varies between versions; check `railway volume --help` / `railway volume add --help`.
railway volume add --mount-path /app/data --service briefready-ai   # or via the dashboard: service → Settings → Volumes
railway volume list                       # confirm the volume is mounted at /app/data
MSYS_NO_PATHCONV=1 railway variable set DATABASE_URL=sqlite:////app/data/briefready.db --service briefready-ai
# PUBLIC_BASE_URL is optional (links are derived from the request host when empty)
```

Then deploy with `railway up --detach`. The entrypoint runs `alembic upgrade head` against the volume on first
start. Verify persistence: create a project, run `railway redeploy`, reload the project URL — it must still open.
If the volume is attached at a different mount path, change `DATABASE_URL` to that path.

## R3.3 Variables to set on the Railway service

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | `sqlite:////app/data/briefready.db` (option A) or the PostgreSQL URL (option B) |
| `PUBLIC_BASE_URL` | `https://briefready-ai-production.up.railway.app` (used to build client links; optional — derived from the request host when empty) |
| `SEMANTIC_VERIFICATION_ENABLED` | `true` |
| `OCR_ENABLED` | `true` |
| `MAX_UPLOAD_BYTES`, `MAX_FILES_PER_PROJECT`, `MAX_SOURCES_TOTAL_CHARS` | defaults (10 MB, 5, 40,000) or tighter for the Free plan |
| `SEMANTIC_MAX_CHECKS` | `20` (lower it to cut Gemini quota use) |
| `CLIENT_RATE_LIMIT_PER_MINUTE`, `CLIENT_SUBMIT_RATE_LIMIT_PER_MINUTE`, `UPLOAD_RATE_LIMIT_PER_MINUTE` | defaults (60, 10, 10) |
| Existing Round 2 variables | unchanged (`GEMINI_API_KEY` secret, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `APP_ENV=production`, `FRONTEND_DIST_DIR=/app/frontend_dist`, …) |

Never print or commit the key. Use `MSYS_NO_PATHCONV=1` in Git Bash when setting paths like `/app/data`.

## R3.4 Deploy procedure (after approval)

```bash
# 0. Backup: option A — copy the existing DB file from the volume before redeploying (if any);
#    option B — pg_dump. There is no data yet on the current stateless deployment.
# 1. Build the image locally (optional sanity check): docker build -t briefready-r3 .
# 2. Deploy from the repository root (linked to project briefready-ai / service briefready-ai)
railway up --detach --message "Round 3: persistent projects, client clarification, semantic verification, multimodal sources"
railway deployment list            # wait for SUCCESS
railway logs -n 80                 # expect: "Running upgrade  -> bb3f1984a4a1" then "Application startup complete"
# 3. Verify
curl -s https://briefready-ai-production.up.railway.app/api/health
#    expect status=ok, version=3.0.0, ai_configured=true, db_ok=true, semantic_enabled=true, ocr_enabled=true
python scripts/verify_round3_production.py https://briefready-ai-production.up.railway.app
node scripts/e2e_clarification.mjs https://briefready-ai-production.up.railway.app
python scripts/verify_production.py https://briefready-ai-production.up.railway.app   # Round 2 checks still pass
```

### Rollback plan

1. **App rollback:** `railway rollback` / redeploy the previous deployment id from `railway deployment list`.
   Migrations are additive (new tables only); the Round 2 image ignores them and keeps working.
2. **Migration rollback (only if needed):** `railway run alembic downgrade -1` drops the Round 3 tables (data in
   them is lost) — take a backup first.
3. **Data backup:** option A — copy `/app/data/briefready.db` from the volume; option B — `pg_dump`.
4. **Stop the new features without rollback:** set `SEMANTIC_VERIFICATION_ENABLED=false` / `OCR_ENABLED=false`;
   the legacy `/api/analyze` endpoint stays available at all times.

## R3.5 Post-deploy checks specific to Round 3

- `/api/health` → `db_ok: true`, `version: "3.0.0"`.
- Create a project on the public URL, refresh, confirm it is still there (volume/DB persistence).
- Share a link, open it in a separate browser (no login), answer, confirm the freelancer page updates without a
  refresh (SSE through the Railway edge; `X-Accel-Buffering: no` and `Cache-Control: no-cache` are set).
- Upload a PDF and a screenshot on the public URL; confirm provenance and OCR.
- Check `railway logs` for the absence of request text, answers, tokens and keys.
- Watch `railway usage` for the first hours after enabling uploads/OCR/semantic checks; keep within the $5 free
  allowance.
