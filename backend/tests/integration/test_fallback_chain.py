"""Chaos test: the primary provider is down, data must still arrive."""

from datetime import UTC, date, datetime, timedelta

import pytest
from redis.asyncio import Redis

from copilot.adapters.resilient import FallbackProvider, ResilientProvider
from copilot.infra.circuit_breaker import CircuitBreaker, CircuitState
from copilot.infra.clock import FixedClock
from copilot.infra.rate_limit import Limit, RateLimiter
from copilot.infra.retry import RetryPolicy
from copilot.ports.errors import ProviderNotFound, ProviderUnavailable
from copilot.ports.market_data import DailyBar, FetchResult


class FakeProvider:
    def __init__(self, name: str, *, fail_with: Exception | None = None) -> None:
        self.name = name
        self.fail_with = fail_with
        self.calls = 0

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        self.calls += 1
        if self.fail_with:
            raise self.fail_with
        bar = DailyBar(symbol, start, 10, 11, 9, 10.5, 10.5, 100)
        return FetchResult(self.name, "eod", 1, [bar], payload=[])


def _resilient(redis: Redis, inner: FakeProvider, clock: FixedClock) -> ResilientProvider:
    policy = RetryPolicy(max_attempts=2, base_seconds=0)
    return ResilientProvider(
        inner,
        RateLimiter(redis, inner.name, [Limit(1000, 60)]),
        CircuitBreaker(redis, inner.name, clock, failure_threshold=3),
        policy,
    )


async def test_primary_outage_falls_back_and_breaker_stops_hammering(redis: Redis) -> None:
    clock = FixedClock(datetime(2025, 1, 2, tzinfo=UTC))
    primary = FakeProvider("tiingo", fail_with=ProviderUnavailable("tiingo", "HTTP 503"))
    backup = FakeProvider("yfinance")
    chain = FallbackProvider([_resilient(redis, primary, clock), _resilient(redis, backup, clock)])

    sessions = [date(2025, 1, 2) + timedelta(days=i) for i in range(10)]
    results = [await chain.fetch_daily("SPY", day, day) for day in sessions]

    assert all(r.source == "yfinance" for r in results)
    assert [r.bars[0].bar_date for r in results] == sessions  # 0 lost days
    breaker = CircuitBreaker(redis, "tiingo", clock)
    assert await breaker.state() is CircuitState.OPEN
    # 3 failed fetches x 2 attempts each tripped the breaker; later days skipped tiingo.
    assert primary.calls == 6


async def test_all_not_found_is_not_found(redis: Redis) -> None:
    clock = FixedClock(datetime(2025, 1, 2, tzinfo=UTC))
    missing = ProviderNotFound("x", "unknown")
    chain = FallbackProvider(
        [
            _resilient(redis, FakeProvider("a", fail_with=missing), clock),
            _resilient(redis, FakeProvider("b", fail_with=missing), clock),
        ]
    )

    with pytest.raises(ProviderNotFound, match="all providers"):
        await chain.fetch_daily("ZZZZ", date(2025, 1, 2), date(2025, 1, 2))
