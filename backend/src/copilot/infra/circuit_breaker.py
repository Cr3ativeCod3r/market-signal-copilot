"""Per-provider circuit breaker with shared state in Redis (DDIA ch. 2).

closed     calls pass. Transient failures are counted in a sliding window.
open       after ``failure_threshold`` failures: calls fail immediately
           (no load on a struggling provider) until ``cooldown`` passes.
half-open  after the cooldown, exactly one probe call is let through.
           Success closes the circuit; failure reopens it.

Only timeouts and unavailability count. A 404 for a bad symbol or a rate
limit (ours or theirs) says nothing about the provider's health.
"""

from collections.abc import Awaitable, Callable
from datetime import timedelta
from enum import StrEnum

from redis.asyncio import Redis

from copilot.infra.metrics import CIRCUIT_OPEN
from copilot.ports.clock import Clock
from copilot.ports.errors import ProviderError, ProviderTimeout, ProviderUnavailable


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(
        self,
        redis: Redis,
        provider: str,
        clock: Clock,
        *,
        failure_threshold: int = 5,
        window: timedelta = timedelta(minutes=1),
        cooldown: timedelta = timedelta(minutes=5),
    ) -> None:
        self._redis = redis
        self.provider = provider
        self._clock = clock
        self._threshold = failure_threshold
        self._window = window
        self._cooldown = cooldown
        prefix = f"circuit:{provider}"
        self._failures_key = f"{prefix}:failures"
        self._open_until_key = f"{prefix}:open_until"
        self._probe_key = f"{prefix}:probe"

    def _now(self) -> float:
        return self._clock.now().timestamp()

    async def state(self) -> CircuitState:
        open_until = await self._redis.get(self._open_until_key)
        if open_until is None:
            return CircuitState.CLOSED
        return CircuitState.OPEN if self._now() < float(open_until) else CircuitState.HALF_OPEN

    async def _allow(self) -> None:
        state = await self.state()
        if state is CircuitState.OPEN:
            raise ProviderUnavailable(self.provider, "circuit open")
        if state is CircuitState.HALF_OPEN:
            got_probe = await self._redis.set(
                self._probe_key, "1", nx=True, ex=int(self._cooldown.total_seconds())
            )
            if not got_probe:
                raise ProviderUnavailable(self.provider, "circuit half-open, probe in flight")

    async def _record_success(self) -> None:
        await self._redis.delete(self._failures_key, self._open_until_key, self._probe_key)
        CIRCUIT_OPEN.labels(self.provider).set(0)

    async def _record_failure(self) -> None:
        if await self.state() is CircuitState.HALF_OPEN:
            await self._open()
            return
        failures = await self._redis.incr(self._failures_key)
        if failures == 1:
            await self._redis.expire(self._failures_key, int(self._window.total_seconds()))
        if failures >= self._threshold:
            await self._open()

    async def _open(self) -> None:
        open_until = self._now() + self._cooldown.total_seconds()
        await self._redis.set(self._open_until_key, open_until)
        await self._redis.delete(self._failures_key, self._probe_key)
        CIRCUIT_OPEN.labels(self.provider).set(1)

    async def call[T](self, fn: Callable[[], Awaitable[T]]) -> T:
        """Run ``fn`` through the breaker."""
        await self._allow()
        try:
            result = await fn()
        except (ProviderTimeout, ProviderUnavailable):
            await self._record_failure()
            raise
        except ProviderError:
            raise  # answered, just not with data: neither healthy nor unhealthy
        await self._record_success()
        return result
