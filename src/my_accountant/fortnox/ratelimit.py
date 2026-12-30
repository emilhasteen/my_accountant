"""Fortnox allows 25 calls in 5 seconds for each company. The rest wait for their turn."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from threading import Lock

CALLS = 25
SECONDS = 5.0
_SHORTEST_WAIT = 0.01


class RateLimiter:
    """The calls for one company."""

    def __init__(self, clock: Callable[[], float], sleep: Callable[[float], None]) -> None:
        self._clock = clock
        self._sleep = sleep
        self._lock = Lock()
        self._times: deque[float] = deque(maxlen=CALLS)

    def wait(self) -> None:
        """Return when one more call may be made. Those who wait are let through in turn."""
        with self._lock:
            while (left := self._left()) > 0:
                self._sleep(max(left, _SHORTEST_WAIT))
            self._times.append(self._clock())

    def _left(self) -> float:
        if len(self._times) < CALLS:
            return 0
        since = self._clock() - self._times[0]
        # A clock that has been set back must not stop the calls.
        return SECONDS - since if since >= 0 else 0
