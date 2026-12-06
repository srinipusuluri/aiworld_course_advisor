"""In-memory limiters. Single-process only: fine for dev / one container; use WAF + DynamoDB counters when scaled out."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindow:
    def __init__(self, limit: int, window: float = 60.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """-> (allowed, retry_after_seconds)"""
        now = self.clock()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, max(1, int(self.window - (now - q[0])) + 1)
            q.append(now)
            if len(self._hits) > 10_000:   # crude memory bound
                for k in [k for k, v in self._hits.items() if not v][:5000]:
                    self._hits.pop(k, None)
            return True, 0


class ThreadBudget:
    """Per-thread turn and (estimated) token caps."""

    def __init__(self, max_turns: int, max_tokens: int):
        self.max_turns, self.max_tokens = max_turns, max_tokens
        self._u: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        self._lock = threading.Lock()

    def check(self, thread_id: str) -> str | None:
        with self._lock:
            t, k = self._u[thread_id]
        if t >= self.max_turns:
            return "turn_limit"
        if k >= self.max_tokens:
            return "token_limit"
        return None

    def add(self, thread_id: str, chars_in: int, chars_out: int):
        with self._lock:
            u = self._u[thread_id]
            u[0] += 1
            u[1] += (chars_in + chars_out) // 4

    def drop(self, thread_ids):
        with self._lock:
            for t in thread_ids:
                self._u.pop(t, None)
