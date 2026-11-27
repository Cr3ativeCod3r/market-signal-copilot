"""yfinance end-of-day prices (fallback source).

yfinance is unofficial and synchronous: it runs in a worker thread, and
Yahoo can throttle an IP for hours (``YFRateLimitError``). That is why
it is the fallback, not the primary. Personal/research use only.
"""

import asyncio
import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from copilot.ports.errors import ProviderDataInvalid, ProviderRateLimited, ProviderUnavailable
from copilot.ports.market_data import DailyBar, FetchResult

PARSER_VERSION = 1

HistoryFetcher = Callable[[str, date, date], pd.DataFrame]


def _download(symbol: str, start: date, end: date) -> pd.DataFrame:
    # yfinance's `end` is exclusive.
    frame: pd.DataFrame = yf.Ticker(symbol).history(
        start=start, end=end + timedelta(days=1), auto_adjust=False
    )
    return frame


def _json_number(value: Any) -> Any:
    """NaN and infinities aren't valid JSON (Postgres rejects them): store null."""
    return None if isinstance(value, float) and not math.isfinite(value) else value


def to_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Turn yfinance's DataFrame into a JSON-serialisable payload."""
    return [
        {
            "date": pd.Timestamp(idx).date().isoformat(),  # type: ignore[arg-type]
            "open": _json_number(row["Open"]),
            "high": _json_number(row["High"]),
            "low": _json_number(row["Low"]),
            "close": _json_number(row["Close"]),
            "adj_close": _json_number(row.get("Adj Close")),
            "volume": _json_number(row["Volume"]),
        }
        for idx, row in frame.iterrows()
    ]


def _price(value: Any) -> float:
    """A missing price becomes NaN, so validation quarantines the bar with a reason."""
    return math.nan if value is None else float(value)


def parse_records(symbol: str, payload: Any) -> list[DailyBar]:
    try:
        return [
            DailyBar(
                symbol=symbol,
                bar_date=date.fromisoformat(r["date"]),
                open=_price(r["open"]),
                high=_price(r["high"]),
                low=_price(r["low"]),
                close=_price(r["close"]),
                adj_close=None if r.get("adj_close") is None else float(r["adj_close"]),
                volume=-1 if r["volume"] is None else int(r["volume"]),  # -1: unknown, rejected
            )
            for r in payload
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderDataInvalid("yfinance", f"malformed record: {exc!r}") from exc


class YahooProvider:
    name = "yfinance"

    def __init__(self, fetch: HistoryFetcher = _download) -> None:
        self._fetch = fetch

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        ticker = symbol.replace(".", "-")
        try:
            frame = await asyncio.to_thread(self._fetch, ticker, start, end)
        except YFRateLimitError as exc:
            raise ProviderRateLimited(self.name, "Yahoo rate limit") from exc
        except Exception as exc:  # yfinance raises many untyped errors
            raise ProviderUnavailable(self.name, f"{type(exc).__name__}: {exc}") from exc

        payload = to_records(frame)
        return FetchResult(
            source=self.name,
            endpoint="Ticker.history",
            parser_version=PARSER_VERSION,
            bars=parse_records(symbol, payload),
            payload=payload,
            request_params={"symbol": symbol, "start": start.isoformat(), "end": end.isoformat()},
        )
