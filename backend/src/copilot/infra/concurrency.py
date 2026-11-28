"""Load shedding: a cap on concurrent work that refuses instead of queueing.

An explanation holds a slot on the local model for tens of seconds.
Queueing more requests behind a busy model only makes every one of them
slow and invites client retries on top (DDIA ch. 2: retry storms).
Refusing at once with 503 and ``Retry-After`` keeps the requests that
were admitted fast and tells the client when to come back.

The cap is per API process. That is enough for a single-node
deployment (ADR-002); several processes would need a shared counter.
"""

from copilot.infra.metrics import EXPLAIN_IN_FLIGHT


class Slot:
    """One admitted unit of work. Releasing it twice is harmless."""

    def __init__(self, limiter: "ConcurrencyLimiter") -> None:
        self._limiter = limiter
        self._released = False

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._limiter._release()


class ConcurrencyLimiter:
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = capacity
        self._in_use = 0

    @property
    def in_use(self) -> int:
        return self._in_use

    def try_acquire(self) -> Slot | None:
        """A slot if one is free, else None. Never waits."""
        if self._in_use >= self.capacity:
            return None
        self._in_use += 1
        EXPLAIN_IN_FLIGHT.set(self._in_use)
        return Slot(self)

    def _release(self) -> None:
        self._in_use -= 1
        EXPLAIN_IN_FLIGHT.set(self._in_use)
