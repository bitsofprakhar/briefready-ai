# AWS EC2 Deployment Guide

Target topology (single Ubuntu EC2 instance):

```
Public user ── HTTPS (443) ──► Caddy (web container) ──► React static bundle (/srv)
                                      │
                                      └── /api/* ──► FastAPI (backend container :8000, internal network only)
                                                          │
                                                          └──► Google Gemini API (egress, HTTPS)
```

> **Status:** the production stack (Dockerfiles, Compose, Caddyfile) has been built and verified **locally**.
> Nothing has been provisioned on AWS yet. Provisioning EC2 and pointing a domain require your AWS account,
> domain/DNS access and approval for the (small) cost — see [Costs](#expected-costs).

---

## 1. Prerequisites

- AWS account with permission to create an EC2 instance, security group and (optionally) an Elastic IP.
- A domain (or subdomain) whose DNS you control, e.g. `briefready.yourdomain.com`.
- A Google Gemini API key.
- The repository pushed to GitHub (see [section 10](#10-push-the-repository)).

## 2. Choose the instance

| Item | Recommendation | Why |
| --- | --- | --- |
| AMI | Ubuntu Server 24.04 LTS (x86_64) | Long-term support, current Docker packages |
| Instance type | **t3.micro** (2 vCPU burstable, 1 GiB RAM) | The backend is stateless I/O-bound (waiting on Gemini); the images are ~300 MB + ~70 MB and memory use is low. `t3.small` (2 GiB) is a comfortable upgrade if you add traffic or a second worker. |
| Storage | 20 GB gp3 | Docker images, logs, Caddy certificates |
| Region | Closest to your users (e.g. `ap-south-1` Mumbai for India) | Latency; also check Gemini API region availability |

**Measured basis:** production images are `briefready-backend` ≈ 298 MB and `briefready-web` ≈ 70 MB; the local
production stack ran both containers healthy well within 1 GiB. (No production load test has been run yet —
re-check memory with `docker stats` after the first live deployment and move to `t3.small` if needed.)

## 3. Security group

| Direction | Port | Source | Purpose |
| --- | --- | --- | --- |
| Inbound | 22 (SSH) | **Your IP /32 only** | Administration |
| Inbound | 80 (HTTP) | 0.0.0.0/0, ::/0 | ACME challenge + redirect to HTTPS |
| Inbound | 443 (HTTPS) | 0.0.0.0/0, ::/0 | Public app (TCP and UDP 443 for HTTP/3) |
| Outbound | 443 | 0.0.0.0/0 | Gemini API, OS/Docker updates, Let's Encrypt |

Do **not** open port 8000 — the backend is not published by Compose and is reachable only on the internal
Docker network.

## 4. Launch the instance (console or CLI)

Console: EC2 → Launch instance → Ubuntu 24.04 LTS → t3.micro → 20 GB gp3 → security group as above → create or
reuse a key pair (`.pem`).

CLI equivalent (replace the AMI id, key name, region and your IP):

```bash
aws ec2 run-instances \
  --region ap-south-1 \
  --image-id ami-0f58b397bc5c1f2e8 \
  --instance-type t3.micro \
  --key-name briefready-key \
  --security-group-ids sg-xxxxxxxx \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":20,"VolumeType":"gp3"}}]' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=briefready-ai}]'
```

Optionally allocate and associate an **Elastic IP** so the public address is stable across stops/starts.

## 5. DNS

Create an **A record**: `briefready.yourdomain.com` → EC2 public (Elastic) IP. Wait until it resolves
(`dig +short briefready.yourdomain.com`). Caddy's automatic HTTPS needs DNS to point at the instance and ports
80/443 to be open.

## 6. Install Docker and Compose on Ubuntu

```bash
ssh -i briefready-key.pem ubuntu@<EC2_PUBLIC_IP>

sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker ubuntu        # log out and back in for this to take effect
docker --version && docker compose version
```

## 7. Clone and configure

```bash
git clone https://github.com/<your-org>/briefready-ai.git
cd briefready-ai

cp .env.production.example .env
chmod 600 .env
nano .env
```

Set at least:

```dotenv
GEMINI_API_KEY=your-real-gemini-key
SITE_ADDRESS=briefready.yourdomain.com
GEMINI_MODEL=gemini-2.5-flash
RATE_LIMIT_PER_MINUTE=10
```

`.env` is git-ignored. Never bake the key into an image or commit it.

## 8. Start the stack

```bash
docker compose up -d --build
docker compose ps
```

Expected: `briefready-backend-1` → `Up (healthy)` (port 8000 internal only), `briefready-web-1` →
`Up (healthy)` publishing `0.0.0.0:80` and `0.0.0.0:443`. On first start Caddy obtains a Let's Encrypt
certificate for `SITE_ADDRESS` (requires DNS + open 80/443).

## 9. Verify

```bash
# On the instance
docker compose ps
docker compose logs --tail=50 web
docker compose logs --tail=50 backend
curl -s https://briefready.yourdomain.com/api/health

# From your machine
curl -sI https://briefready.yourdomain.com/ | head -20          # 200, HSTS, nosniff, X-Frame-Options
curl -s https://briefready.yourdomain.com/api/health            # {"status":"ok","ai_configured":true,...}
curl -s -o /dev/null -w "%{http_code}\n" http://<EC2_PUBLIC_IP>:8000/api/health   # must NOT connect
```

Then from a **public network** and an **incognito browser**:

1. Open `https://briefready.yourdomain.com` — padlock valid, no login prompt.
2. Paste a fresh client request (or load a sample) → **Analyse request**.
3. Watch stages complete one by one (each is a real backend stage report).
4. Confirm the three sections, select a requirement and see its highlight in the original text, expand
   "Why this classification?".
5. Use **Copy questions** in the Decision centre.
6. Open the **brief editor**, edit the title and a paragraph, tick a deliverable, **Copy brief**, paste elsewhere
   and confirm the edits are present.

### Updating the app

```bash
cd ~/briefready-ai
git pull
docker compose up -d --build
```

### Useful operations

```bash
docker compose logs -f --tail=100       # structured metadata logs only (no client text)
docker stats --no-stream                # memory/CPU — use to confirm instance sizing
docker compose restart backend
docker compose down                     # stop (add -v only if you also want to drop Caddy certificates)
```

## 10. Push the repository

The project is not yet a git repository. From the project root:

```bash
git init
git add .
git status                              # confirm .env / node_modules / .venv are NOT staged
git commit -m "BriefReady AI — Round 2 MVP"
git branch -M main
git remote add origin https://github.com/<your-org>/briefready-ai.git
git push -u origin main
```

Publishing to GitHub is an external action — do it when you are ready (approval required before publishing).

## 11. Expected costs

Approximate on-demand prices (verify current AWS pricing for your region):

| Resource | Approx. monthly cost |
| --- | --- |
| EC2 t3.micro on-demand (ap-south-1) | ~US$8–10 |
| 20 GB gp3 EBS | ~US$2 |
| Elastic IP (attached to a running instance) | $0 |
| Data transfer | negligible at demo traffic |
| **Total** | **≈ US$10–12 / month** (or lower with a Savings Plan / free-tier eligibility) |

Google Gemini API usage on the free tier is subject to rate limits; paid usage is billed per token by Google.

## 12. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `web` container restarts, logs mention ACME / certificate | DNS not pointing at the instance, or ports 80/443 blocked | Check the A record and security group; `docker compose logs web` |
| `/api/health` shows `ai_configured: false` | `GEMINI_API_KEY` missing in `.env` | Set it, then `docker compose up -d` |
| `429 ai_rate_limited` from `/api/analyze` | Gemini free-tier quota | Wait, lower traffic, or use a billed key / different `GEMINI_MODEL` |
| `504 ai_timeout` repeatedly | Slow model or network egress blocked | Check outbound 443; raise `GEMINI_TIMEOUT_SECONDS` |
| `backend` unhealthy | App failed to start | `docker compose logs backend` |
| Rate limit hits during judging | Many judges behind one NAT share an IP | Raise `RATE_LIMIT_PER_MINUTE` in `.env` and restart |
