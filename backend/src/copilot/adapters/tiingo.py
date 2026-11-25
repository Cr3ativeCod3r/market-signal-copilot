"""Tiingo end-of-day prices (primary US source).

Docs: https://api.tiingo.com/documentation/end-of-day
Free tier: 50 requests/hour, 1000/day. Rate limiting is applied by the
caller (token bucket), not here.
"""

from datetime import date
from typing import Any

import httpx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid
from copilot.ports.market_data import DailyBar, FetchResult

PARSER_VERSION = 1


def to_tiingo_symbol(symbol: str) -> str:
    return symbol.replace(".", "-")


def parse_daily(symbol: str, payload: Any) -> list[DailyBar]:
    """Parse Tiingo's daily price list. Pure function, so stored payloads can be re-parsed."""
    if not isinstance(payload, list):
        raise ProviderDataInvalid("tiingo", f"expected a list, got {type(payload).__name__}")
    try:
        return [
            DailyBar(
                symbol=symbol,
                bar_date=date.fromisoformat(row["date"][:10]),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                adj_close=float(row["adjClose"]) if row.get("adjClose") is not None else None,
                volume=int(row["volume"]),
            )
            for row in payload
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderDataInvalid("tiingo", f"malformed row: {exc!r}") from exc


class TiingoProvider:
    name = "tiingo"

    def __init__(self, api_key: str | None, client: httpx.AsyncClient | None = None) -> None:
        if not api_key:
            raise ProviderAuthError(self.name, "COPILOT_TIINGO_API_KEY is not set")
        self._client = client or make_client(
            "https://api.tiingo.com", headers={"Authorization": f"Token {api_key}"}
        )

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        path = f"/tiingo/daily/{to_tiingo_symbol(symbol)}/prices"
        params = {"startDate": start.isoformat(), "endDate": end.isoformat()}
        payload = await get_json(self._client, self.name, path, params)
        return FetchResult(
            source=self.name,
            endpoint=path,
            parser_version=PARSER_VERSION,
            bars=parse_daily(symbol, payload),
            payload=payload,
            request_params={"symbol": symbol, **params},
        )

    async def aclose(self) -> None:
        await self._client.aclose()
