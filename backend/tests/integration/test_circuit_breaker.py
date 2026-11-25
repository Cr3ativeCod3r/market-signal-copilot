from datetime import UTC, datetime, timedelta

import pytest
from redis.asyncio import Redis

from copilot.infra.circuit_breaker import CircuitBreaker, CircuitState
from copilot.infra.clock import FixedClock
from copilot.ports.errors import ProviderNotFound, ProviderTimeout, ProviderUnavailable


async def ok() -> str:
    return "ok"


async def timeout() -> str:
    raise ProviderTimeout("p", "slow")


async def not_found() -> str:
    raise ProviderNotFound("p", "no such symbol")


def _breaker(redis: Redis, clock: FixedClock) -> CircuitBreaker:
    return CircuitBreaker(redis, "p", clock, failure_threshold=3, cooldown=timedelta(seconds=60))


async def _fail(breaker: CircuitBreaker, times: int) -> None:
    for _ in range(times):
        with pytest.raises(ProviderTimeout):
            await breaker.call(timeout)


async def test_opens_after_threshold_and_fails_fast(redis: Redis) -> None:
    clock = FixedClock(datetime(2025, 1, 2, tzinfo=UTC))
    breaker = _breaker(redis, clock)

    await _fail(breaker, 3)

    assert await breaker.state() is CircuitState.OPEN
    calls = 0

    async def counted() -> str:
        nonlocal calls
        calls += 1
        return "ok"

    with pytest.raises(ProviderUnavailable, match="circuit open"):
        await breaker.call(counted)
    assert calls == 0  # the provider was never touched


async def test_half_open_probe_closes_on_success(redis: Redis) -> None:
    clock = FixedClock(datetime(2025, 1, 2, tzinfo=UTC))
    breaker = _breaker(redis, clock)
    await _fail(breaker, 3)

    clock.advance(timedelta(seconds=61))

    assert await breaker.state() is CircuitState.HALF_OPEN
    assert await breaker.call(ok) == "ok"
    assert await breaker.state() is CircuitState.CLOSED


async def test_half_open_failure_reopens(redis: Redis) -> None:
    clock = FixedClock(datetime(2025, 1, 2, tzinfo=UTC))
    breaker = _breaker(redis, clock)
    await _fail(breaker, 3)
    clock.advance(timedelta(seconds=61))

    await _fail(breaker, 1)

    assert await breaker.state() is CircuitState.OPEN


async def test_permanent_errors_do_not_trip(redis: Redis) -> None:
    breaker = _breaker(redis, FixedClock(datetime(2025, 1, 2, tzinfo=UTC)))

    for _ in range(5):
        with pytest.raises(ProviderNotFound):
            await breaker.call(not_found)

    assert await breaker.state() is CircuitState.CLOSED


async def test_state_is_shared_between_instances(redis: Redis) -> None:
    clock = FixedClock(datetime(2025, 1, 2, tzinfo=UTC))
    await _fail(_breaker(redis, clock), 3)

    other_worker = _breaker(redis, clock)

    assert await other_worker.state() is CircuitState.OPEN
