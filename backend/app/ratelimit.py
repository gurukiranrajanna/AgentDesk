"""Login rate limiting (AD-82): after repeated failures, refuse attempts for a cooldown.

Kept in memory: V1 is one process on one laptop. A restart clears it.
"""
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field


@dataclass
class LoginLimiter:
    max_failures: int = 5
    window_seconds: float = 15 * 60
    cooldown_seconds: float = 15 * 60
    clock: callable = time.monotonic
    _failures: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))
    _locked_until: dict[str, float] = field(default_factory=dict)

    def retry_after(self, key: str) -> int:
        """Seconds left in the cooldown, or 0 when attempts are allowed."""
        until = self._locked_until.get(key, 0)
        left = until - self.clock()
        if left <= 0:
            self._locked_until.pop(key, None)
            return 0
        return int(left) + 1

    def record_failure(self, key: str) -> None:
        now = self.clock()
        q = self._failures[key]
        q.append(now)
        while q and now - q[0] > self.window_seconds:
            q.popleft()
        if len(q) >= self.max_failures:
            self._locked_until[key] = now + self.cooldown_seconds
            q.clear()

    def record_success(self, key: str) -> None:
        self._failures.pop(key, None)
