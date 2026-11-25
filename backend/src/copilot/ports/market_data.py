"""Market data port: daily OHLCV bars from any provider."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class DailyBar:
    """One session's OHLCV for a symbol, as reported by a provider."""

    symbol: str
    bar_date: date
    open: float
    high: float
    low: float
    close: float
    adj_close: float | None
    volume: int


@dataclass(frozen=True, slots=True)
class FetchResult:
    """Parsed bars plus the raw payload they came from (kept for re-parsing)."""

    source: str
    endpoint: str
    parser_version: int
    bars: list[DailyBar]
    payload: Any
    request_params: dict[str, Any] = field(default_factory=dict)


class MarketDataProvider(Protocol):
    """Fetches end-of-day bars. Raises ``copilot.ports.errors.ProviderError`` subclasses."""

    name: str

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult: ...
