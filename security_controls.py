"""Small process-local request throttling controls.

Use a shared gateway/store for multi-worker or multi-replica production deployments.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque


class RateLimiter:
    def __init__(self, max_keys: int = 10_000) -> None:
        if max_keys < 1:
            raise ValueError("max_keys must be at least 1")
        self._max_keys = max_keys
        self._events: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def policy(path: str) -> tuple[int, int]:
        if path == "/agent/analyze":
            return 8, 60
        if path == "/generate-report":
            return 20, 60
        if path == "/sources/noaa/station-data":
            return 15, 60
        return 120, 60

    def check(self, client_key: str, path: str, now: float | None = None) -> tuple[bool, int]:
        limit, window = self.policy(path)
        current = time.monotonic() if now is None else now
        key = (client_key, path)
        with self._lock:
            events = self._events.get(key)
            if events is None:
                if len(self._events) >= self._max_keys:
                    self._events.popitem(last=False)
                events = deque()
                self._events[key] = events
            else:
                self._events.move_to_end(key)
            cutoff = current - window
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(window - (current - events[0]) + 0.999))
                return False, retry_after
            events.append(current)
            return True, 0


rate_limiter = RateLimiter()
