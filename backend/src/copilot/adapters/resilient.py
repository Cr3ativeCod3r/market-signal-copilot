"""Resilience wrappers around external providers.

``Resilience`` stacks, from the outside in:
    circuit breaker → retry with jitter → token bucket → the real call
so a struggling provider is skipped fast, transient blips are retried,
and every attempt (including retries) spends from the shared budget.

``FallbackProvider`` / ``FallbackNewsProvider`` try providers in order and
report which one answered in the result's ``source``.
"""

import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from functools import partial

import structlog

from copilot.infra.circuit_breaker import CircuitBreaker
from copilot.infra.metrics import PROVIDER_LATENCY, PROVIDER_REQUESTS
from copilot.infra.rate_limit import RateLimiter
from copilot.infra.retry import RetryPolicy, with_retry
from copilot.ports.errors import ProviderError, ProviderNotFound
from copilot.ports.macro import MacroFetchResult, MacroProvider
from copilot.ports.market_data import FetchResult, MarketDataProvider
from copilot.ports.news import NewsFetchResult, NewsProvider

log = structlog.get_logger()


class Resilience:
    def __init__(
        self,
        name: str,
        limiter: RateLimiter,
        breaker: CircuitBreaker,
        policy: RetryPolicy | None = None,
    ) -> None:
        self.name = name
        self._limiter = limiter
        self._breaker = breaker
        self._policy = policy

    async def run[T](self, call: Callable[[], Awaitable[T]]) -> T:
        async def attempt() -> T:
            await self._limiter.acquire()
            started = time.perf_counter()
            try:
                result = await call()
            except ProviderError as exc:
                PROVIDER_REQUESTS.labels(self.name, type(exc).__name__).inc()
                raise
            finally:
                PROVIDER_LATENCY.labels(self.name).observe(time.perf_counter() - started)
            PROVIDER_REQUESTS.labels(self.name, "ok").inc()
            return result

        return await self._breaker.call(lambda: with_retry(attempt, self._policy))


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
        self._resilience = Resilience(inner.name, limiter, breaker, policy)

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        return await self._resilience.run(lambda: self._inner.fetch_daily(symbol, start, end))


class ResilientNewsProvider:
    def __init__(
        self,
        inner: NewsProvider,
        limiter: RateLimiter,
        breaker: CircuitBreaker,
        policy: RetryPolicy | None = None,
    ) -> None:
        self.name = inner.name
        self._inner = inner
        self._resilience = Resilience(inner.name, limiter, breaker, policy)

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult:
        return await self._resilience.run(
            lambda: self._inner.fetch_company_news(symbol, start, end)
        )


class ResilientMacroProvider:
    def __init__(
        self,
        inner: MacroProvider,
        limiter: RateLimiter,
        breaker: CircuitBreaker,
        policy: RetryPolicy | None = None,
    ) -> None:
        self.name = inner.name
        self._inner = inner
        self._resilience = Resilience(inner.name, limiter, breaker, policy)

    async def fetch_series(self, series_id: str, start: date) -> MacroFetchResult:
        return await self._resilience.run(lambda: self._inner.fetch_series(series_id, start))


async def _first_success[T](
    names: Sequence[str], calls: Sequence[Callable[[], Awaitable[T]]], what: str
) -> T:
    errors: list[ProviderError] = []
    for name, call in zip(names, calls, strict=True):
        try:
            return await call()
        except ProviderError as exc:
            errors.append(exc)
            log.warning(
                "provider_failed_trying_next",
                provider=name,
                what=what,
                error=type(exc).__name__,
                detail=exc.detail[:200],  # e.g. "HTTP 429" vs "local rate budget exhausted"
            )
    chain = "fallback(" + ",".join(names) + ")"
    if all(isinstance(e, ProviderNotFound) for e in errors):
        raise ProviderNotFound(chain, f"{what} unknown to all providers")
    raise errors[-1]


class FallbackProvider:
    def __init__(self, providers: Sequence[MarketDataProvider]) -> None:
        if not providers:
            raise ValueError("at least one provider is required")
        self._providers = list(providers)
        self.name = "fallback(" + ",".join(p.name for p in providers) + ")"

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        return await _first_success(
            [p.name for p in self._providers],
            [partial(p.fetch_daily, symbol, start, end) for p in self._providers],
            symbol,
        )


class FallbackNewsProvider:
    def __init__(self, providers: Sequence[NewsProvider]) -> None:
        if not providers:
            raise ValueError("at least one provider is required")
        self._providers = list(providers)
        self.name = "fallback(" + ",".join(p.name for p in providers) + ")"

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult:
        return await _first_success(
            [p.name for p in self._providers],
            [partial(p.fetch_company_news, symbol, start, end) for p in self._providers],
            symbol,
        )
