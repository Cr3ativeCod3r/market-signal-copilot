"""Finnhub company news (primary news source).

Docs: https://finnhub.io/docs/api/company-news (free tier: ~60 calls/min).
"""

from datetime import UTC, date, datetime
from typing import Any

import httpx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid
from copilot.ports.news import NewsArticle, NewsFetchResult

PARSER_VERSION = 1


def parse_company_news(symbol: str, payload: Any) -> list[NewsArticle]:
    if not isinstance(payload, list):
        raise ProviderDataInvalid("finnhub", f"expected a list, got {type(payload).__name__}")
    try:
        return [
            NewsArticle(
                url=row["url"],
                title=row["headline"].strip(),
                summary=(row.get("summary") or "").strip(),
                publisher=row.get("source"),
                published_at=datetime.fromtimestamp(int(row["datetime"]), tz=UTC),
                symbols=(symbol,),
            )
            for row in payload
            if row.get("headline", "").strip() and row.get("url")
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderDataInvalid("finnhub", f"malformed article: {exc!r}") from exc


class FinnhubNewsProvider:
    name = "finnhub"

    def __init__(self, api_key: str | None, client: httpx.AsyncClient | None = None) -> None:
        if not api_key:
            raise ProviderAuthError(self.name, "COPILOT_FINNHUB_API_KEY is not set")
        self._client = client or make_client(
            "https://finnhub.io/api/v1", headers={"X-Finnhub-Token": api_key}
        )

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult:
        params = {
            "symbol": symbol.replace(".", "-"),
            "from": start.isoformat(),
            "to": end.isoformat(),
        }
        payload = await get_json(self._client, self.name, "/company-news", params)
        return NewsFetchResult(
            source=self.name,
            endpoint="/company-news",
            parser_version=PARSER_VERSION,
            articles=parse_company_news(symbol, payload),
            payload=payload,
            request_params={**params, "symbol": symbol},
        )
