"""In-memory sliding-window rate limiter (stateless MVP, single instance).

Limitations: state is per-process and resets on restart; behind a reverse proxy the
client IP comes from the proxy headers (uvicorn --proxy-headers is enabled in Docker).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    def __init__(self, limit_per_minute: int, window_seconds: float = 60.0):
        self.limit = max(1, limit_per_minute)
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int | None = None) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds). `limit` overrides the default for this key."""
        effective_limit = max(1, limit if limit is not None else self.limit)
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            cutoff = now - self.window
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= effective_limit:
                retry_after = max(1, int(self.window - (now - q[0])) + 1)
                return False, retry_after
            q.append(now)
            # Opportunistic cleanup of idle keys
            if len(self._hits) > 5000:
                for k in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
                    del self._hits[k]
            return True, 0
