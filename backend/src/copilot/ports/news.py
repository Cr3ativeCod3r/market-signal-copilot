"""News port: company news articles from any provider."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class NewsArticle:
    url: str
    title: str
    summary: str
    publisher: str | None
    published_at: datetime
    symbols: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NewsFetchResult:
    source: str
    endpoint: str
    parser_version: int
    articles: list[NewsArticle]
    payload: Any
    request_params: dict[str, Any] = field(default_factory=dict)


class NewsProvider(Protocol):
    name: str

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult: ...
