# syntax=docker/dockerfile:1
# ---- Backend image: FastAPI + uvicorn (no secrets baked in; GEMINI_API_KEY comes from the environment)
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install pinned runtime dependencies first for better layer caching
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code + migrations
COPY app ./app
COPY alembic.ini ./alembic.ini
COPY entrypoint.sh ./entrypoint.sh

# Run as a non-root user
RUN chmod +x ./entrypoint.sh && mkdir -p /app/data && \
    useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
# The entrypoint starts as root only to fix ownership of a root-owned mounted volume, then
# drops to the unprivileged appuser (uid 10001) before running migrations and uvicorn.
# USER appuser  (privilege drop happens inside entrypoint.sh)

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"

# Single worker: the in-memory rate limiters and DB-tracked jobs assume one process per container.
# The entrypoint applies Alembic migrations before starting uvicorn.
CMD ["sh", "./entrypoint.sh"]
