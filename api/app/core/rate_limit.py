"""Tiny in-process sliding-window rate limiter.

Good enough for a single API instance (login throttling, per-shop chat limits). Swap for Redis if the
API is ever scaled to several instances.
"""

import time
from collections import deque
from threading import Lock


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _count(self, key: str, now: float) -> int:
        """Drop expired hits; forget the key entirely once it has none (keeps memory bounded)."""
        hits = self._hits.get(key)
        if hits is None:
            return 0
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if not hits:
            del self._hits[key]
            return 0
        return len(hits)

    def is_limited(self, key: str) -> bool:
        with self._lock:
            return self._count(key, time.monotonic()) >= self.limit

    def hit(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._count(key, now)
            self._hits.setdefault(key, deque()).append(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)

    def __len__(self) -> int:
        return len(self._hits)
