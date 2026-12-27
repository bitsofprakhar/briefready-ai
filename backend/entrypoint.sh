#!/bin/sh
# BriefReady AI container entrypoint.
#
# Railway (and Docker) mount persistent volumes owned by root. This script starts as root,
# makes the data directory writable by the unprivileged app user (uid 10001), then drops
# privileges and runs database migrations (with retries while a sleeping database wakes)
# and uvicorn as that non-root user.
set -e

APP_UID="${APP_UID:-10001}"
APP_GID="${APP_GID:-10001}"
DATA_DIR="${DATA_DIR:-/app/data}"

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA_DIR" 2>/dev/null || true
  # Only touch ownership when the directory is not already owned by the app user.
  if [ "$(stat -c '%u' "$DATA_DIR" 2>/dev/null || echo 0)" != "$APP_UID" ]; then
    chown -R "$APP_UID:$APP_GID" "$DATA_DIR" 2>/dev/null || true
  fi
  if command -v setpriv >/dev/null 2>&1; then
    exec setpriv --reuid="$APP_UID" --regid="$APP_GID" --clear-groups sh "$0" "$@"
  elif command -v su >/dev/null 2>&1; then
    exec su -s /bin/sh appuser -c "exec sh '$0'"
  fi
  echo "briefready: no privilege-drop tool found; continuing as root" >&2
fi

MAX_ATTEMPTS="${MIGRATE_MAX_ATTEMPTS:-10}"
attempt=1
while [ "$attempt" -le "$MAX_ATTEMPTS" ]; do
  if python -m alembic upgrade head; then
    break
  fi
  echo "briefready: migration attempt ${attempt}/${MAX_ATTEMPTS} failed; retrying in 2s" >&2
  attempt=$((attempt + 1))
  if [ "$attempt" -gt "$MAX_ATTEMPTS" ]; then
    echo "briefready: migrations failed after ${MAX_ATTEMPTS} attempts; starting the app anyway (health will report db_ok=false)" >&2
    break
  fi
  sleep 2
done

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*' --no-access-log
