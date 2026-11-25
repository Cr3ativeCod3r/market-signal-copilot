"""Resilience wrappers around market data providers.

``ResilientProvider`` stacks, from the outside in:
    circuit breaker → retry with jitter → token bucket → the real adapter
so a struggling provider is skipped fast, transient blips are retried,
and every attempt (including retries) spends from the shared budget.

``FallbackProvider`` tries providers in order (Tiingo → yfinance) and
reports which one answered in ``FetchResult.source``.
"""

import time
from collections.abc import Sequence
from datetime import date

import structlog

from copilot.infra.circuit_breaker import CircuitBreaker
from copilot.infra.metrics import PROVIDER_LATENCY, PROVIDER_REQUESTS
from copilot.infra.rate_limit import RateLimiter
from copilot.infra.retry import RetryPolicy, with_retry
from copilot.ports.errors import ProviderError, ProviderNotFound
from copilot.ports.market_data import FetchResult, MarketDataProvider

log = structlog.get_logger()


class ResilientProvider:
    def __init__(
        self,
        inner: MarketDataProvider,
        limiter: RateLimiter,
        breaker: CircuitBreaker,
        policy: RetryPolicy | None = None,
    ) -> None:
        self.name = inner.name
        self._inner = inner
        self._limiter = limiter
        self._breaker = breaker
        self._policy = policy

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        async def attempt() -> FetchResult:
            await self._limiter.acquire()
            started = time.perf_counter()
            try:
                result = await self._inner.fetch_daily(symbol, start, end)
            except ProviderError as exc:
                PROVIDER_REQUESTS.labels(self.name, type(exc).__name__).inc()
                raise
            finally:
                PROVIDER_LATENCY.labels(self.name).observe(time.perf_counter() - started)
            PROVIDER_REQUESTS.labels(self.name, "ok").inc()
            return result

        return await self._breaker.call(lambda: with_retry(attempt, self._policy))


class FallbackProvider:
    def __init__(self, providers: Sequence[MarketDataProvider]) -> None:
        if not providers:
            raise ValueError("at least one provider is required")
        self._providers = list(providers)
        self.name = "fallback(" + ",".join(p.name for p in providers) + ")"

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        errors: list[ProviderError] = []
        for provider in self._providers:
            try:
                return await provider.fetch_daily(symbol, start, end)
            except ProviderError as exc:
                errors.append(exc)
                log.warning(
                    "provider_failed_trying_next",
                    provider=provider.name,
                    symbol=symbol,
                    error=type(exc).__name__,
                )
        if all(isinstance(e, ProviderNotFound) for e in errors):
            raise ProviderNotFound(self.name, f"{symbol} unknown to all providers")
        raise errors[-1]
