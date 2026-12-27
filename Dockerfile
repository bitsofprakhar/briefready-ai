# syntax=docker/dockerfile:1
# BriefReady AI — single-service Railway image.
#
# One container serves BOTH the built React SPA and the FastAPI backend on the same origin
# (dynamic $PORT). The Gemini API key is never baked in; it is supplied as a Railway
# service variable at runtime and read only by the backend.

# ---- Stage 1: build the React production bundle ----
FROM node:22-alpine AS frontend-build

WORKDIR /web

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
# Same-origin API calls: the FastAPI app serves the SPA and /api on one port.
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

# ---- Stage 2: FastAPI runtime (serves /api + the built SPA) ----
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FRONTEND_DIST_DIR=/app/frontend_dist

WORKDIR /app

COPY backend/requirements.txt backend/alembic.ini ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/entrypoint.sh ./entrypoint.sh
COPY --from=frontend-build /web/dist ./frontend_dist

RUN chmod +x ./entrypoint.sh && mkdir -p /app/data && \
    useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
# The entrypoint starts as root only to fix ownership of a root-owned mounted volume
# (Railway mounts volumes as root), then drops to the unprivileged appuser (uid 10001)
# before running migrations and uvicorn. No application code runs as root.
# USER appuser  (privilege drop happens inside entrypoint.sh)

# Railway injects PORT; bind to it dynamically (fallback 8000 for local runs).
ENV PORT=8000
EXPOSE 8000

# Single worker: the in-memory rate limiters and DB-tracked jobs assume one process.
# The entrypoint runs Alembic migrations (with retries for a sleeping database) before starting uvicorn.
# Default DATABASE_URL is SQLite under /app/data (attach a Railway volume there to persist it),
# or set DATABASE_URL to a PostgreSQL connection string.
CMD ["sh", "./entrypoint.sh"]
