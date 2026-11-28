"""Composition root: builds real adapters from settings.

Everything that knows about concrete classes lives here, so services
only ever see ports.
"""

import structlog
from redis.asyncio import Redis

from copilot.adapters.finnhub import FinnhubNewsProvider
from copilot.adapters.fred import FredProvider
from copilot.adapters.marketaux import MarketauxNewsProvider
from copilot.adapters.resilient import (
    FallbackNewsProvider,
    FallbackProvider,
    ResilientMacroProvider,
    ResilientNewsProvider,
    ResilientProvider,
)
from copilot.adapters.tiingo import TiingoProvider
from copilot.adapters.yahoo import YahooProvider
from copilot.infra.circuit_breaker import CircuitBreaker
from copilot.infra.rate_limit import Limit, RateLimiter
from copilot.infra.settings import Settings
from copilot.ports.clock import Clock
from copilot.ports.macro import MacroProvider
from copilot.ports.market_data import MarketDataProvider
from copilot.ports.news import NewsProvider

log = structlog.get_logger()


def _limiter(redis: Redis, settings: Settings, name: str) -> RateLimiter:
    limits = [Limit(c, w) for c, w in settings.rate_limits.get(name, [(60, 60)])]
    return RateLimiter(redis, name, limits)


def build_market_data(settings: Settings, redis: Redis, clock: Clock) -> MarketDataProvider:
    """Tiingo (if a key is configured) with yfinance as fallback."""
    chain: list[MarketDataProvider] = []
    inner: list[MarketDataProvider] = []
    if settings.tiingo_api_key:
        inner.append(TiingoProvider(settings.tiingo_api_key.get_secret_value()))
    else:
        log.warning("tiingo_disabled_no_api_key")
    inner.append(YahooProvider())
    for provider in inner:
        chain.append(
            ResilientProvider(
                provider,
                _limiter(redis, settings, provider.name),
                CircuitBreaker(redis, provider.name, clock),
            )
        )
    return FallbackProvider(chain)


def build_macro(settings: Settings, redis: Redis, clock: Clock) -> MacroProvider:
    """FRED/ALFRED. Raises ``ProviderAuthError`` when no API key is configured."""
    key = settings.fred_api_key.get_secret_value() if settings.fred_api_key else None
    fred = FredProvider(key)
    return ResilientMacroProvider(
        fred, _limiter(redis, settings, fred.name), CircuitBreaker(redis, fred.name, clock)
    )


def build_news(settings: Settings, redis: Redis, clock: Clock) -> NewsProvider:
    """Finnhub with Marketaux as fallback, each only if its key is configured."""
    inner: list[NewsProvider] = []
    if settings.finnhub_api_key:
        inner.append(FinnhubNewsProvider(settings.finnhub_api_key.get_secret_value()))
    if settings.marketaux_api_key:
        inner.append(MarketauxNewsProvider(settings.marketaux_api_key.get_secret_value()))
    if not inner:
        raise ValueError(
            "no news provider: set COPILOT_FINNHUB_API_KEY or COPILOT_MARKETAUX_API_KEY"
        )
    return FallbackNewsProvider(
        [
            ResilientNewsProvider(
                p, _limiter(redis, settings, p.name), CircuitBreaker(redis, p.name, clock)
            )
            for p in inner
        ]
    )


def build_audit_sample(settings: Settings, redis: Redis, clock: Clock) -> MarketDataProvider:
    """yfinance, rate-limited and behind its breaker, to cross-check stored closes.

    With a Tiingo key the stored bars mostly come from Tiingo, so this is a
    second opinion. Without one both sides are yfinance and the sample only
    catches revisions.
    """
    provider = YahooProvider()
    return ResilientProvider(
        provider,
        _limiter(redis, settings, provider.name),
        CircuitBreaker(redis, provider.name, clock),
    )
