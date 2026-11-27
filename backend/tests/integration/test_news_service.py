from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.db import create_session_factory
from copilot.infra.tables import news_articles
from copilot.ports.errors import ProviderUnavailable
from copilot.ports.news import NewsArticle, NewsFetchResult
from copilot.services.news import ingest_news
from tests.integration.seed import seed_instruments


class FakeNews:
    name = "fake"

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult:
        if symbol == "NSDOWN":
            raise ProviderUnavailable(self.name, "HTTP 503")
        article = NewsArticle(
            url=f"https://example.com/{symbol}/story",
            title=f"{symbol} reports results",
            summary="",
            publisher="Example",
            published_at=datetime(2025, 3, 3, 14, tzinfo=UTC),
            symbols=(symbol,),
        )
        return NewsFetchResult(self.name, "/news", 1, [article], [{"symbol": symbol}])


async def test_ingests_news_and_skips_failing_symbols(engine: AsyncEngine) -> None:
    await seed_instruments(engine, ["NSA", "NSDOWN"])
    sessions = create_session_factory(engine)
    window = (date(2025, 3, 1), date(2025, 3, 5))

    first = await ingest_news(sessions, FakeNews(), ["NSA", "NSDOWN", "UNKNOWN"], *window)
    again = await ingest_news(sessions, FakeNews(), ["NSA"], *window)

    assert first == {"inserted": 1, "duplicates": 0, "failed": 1}
    assert (again["inserted"], again["duplicates"]) == (0, 1)
    async with engine.connect() as conn:
        count = (
            await conn.execute(
                select(func.count()).where(news_articles.c.title == "NSA reports results")
            )
        ).scalar_one()
    assert count == 1
