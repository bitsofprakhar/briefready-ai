# Deployment Guide — Railway (production) + local Docker Compose

**Live production URL:** <https://briefready-ai-production.up.railway.app>
**Repository:** <https://github.com/bitsofprakhar/briefready-ai>

BriefReady AI runs on **Railway** as a **single service**: one container serves the FastAPI backend
(`/api/*`) and the built React SPA on the same origin over Railway-provided HTTPS. No Caddy, no separate
web service, no database, no volumes.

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
| Config as code | `railway.toml` | Builder `DOCKERFILE`, healthcheck path, restart policy, 1 replica. (Railway also stores these settings on the service instance.) |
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
| `GEMINI_MODEL` | `gemini-2.5-flash` |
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

Because the app is stateless (no volumes, no database), deleting the project loses nothing except the
deployed copy; everything is reproducible from GitHub + the Dockerfile.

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
