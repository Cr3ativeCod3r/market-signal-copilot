"""Marketaux news (fallback news source).

Docs: https://www.marketaux.com/documentation (free tier: ~100 requests/day).
"""

from datetime import date, datetime, timedelta
from typing import Any

import httpx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid
from copilot.ports.news import NewsArticle, NewsFetchResult

PARSER_VERSION = 1


def parse_news(symbol: str, payload: Any) -> list[NewsArticle]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ProviderDataInvalid("marketaux", "expected an object with a 'data' list")
    try:
        articles = []
        for row in payload["data"]:
            if not (row.get("title") or "").strip():
                continue
            mentioned = {e["symbol"].replace("-", ".") for e in row.get("entities") or []}
            articles.append(
                NewsArticle(
                    url=row["url"],
                    title=row["title"].strip(),
                    summary=(row.get("description") or row.get("snippet") or "").strip(),
                    publisher=row.get("source"),
                    published_at=datetime.fromisoformat(row["published_at"].replace("Z", "+00:00")),
                    symbols=tuple(sorted(mentioned | {symbol})),
                )
            )
        return articles
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderDataInvalid("marketaux", f"malformed article: {exc!r}") from exc


class MarketauxNewsProvider:
    name = "marketaux"

    def __init__(self, api_key: str | None, client: httpx.AsyncClient | None = None) -> None:
        if not api_key:
            raise ProviderAuthError(self.name, "COPILOT_MARKETAUX_API_KEY is not set")
        self._api_key = api_key
        self._client = client or make_client("https://api.marketaux.com/v1")

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult:
        params = {
            "symbols": symbol.replace(".", "-"),
            "filter_entities": "true",
            "language": "en",
            "published_after": f"{start.isoformat()}T00:00",
            "published_before": f"{(end + timedelta(days=1)).isoformat()}T00:00",
        }
        payload = await get_json(
            self._client, self.name, "/news/all", {**params, "api_token": self._api_key}
        )
        return NewsFetchResult(
            source=self.name,
            endpoint="/news/all",
            parser_version=PARSER_VERSION,
            articles=parse_news(symbol, payload),
            payload=payload,
            request_params={**params, "symbol": symbol},  # never store the token
        )
