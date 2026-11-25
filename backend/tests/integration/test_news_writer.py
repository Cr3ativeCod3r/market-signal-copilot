from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.infra.tables import news_articles, news_mentions
from copilot.ingestion.news import NewsWriter, NewsWriteReport
from copilot.ports.news import NewsArticle, NewsFetchResult
from copilot.repositories.instruments import InstrumentRepository

AT = datetime(2025, 3, 4, 14, tzinfo=UTC)


def _result(source: str, *articles: NewsArticle) -> NewsFetchResult:
    return NewsFetchResult(source, "/news", 1, list(articles), payload=[])


async def test_same_story_from_two_providers_is_stored_once(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol=x, name=x) for x in ("NWA", "NWB")])
        ids = await repo.ids_by_symbol()

    finnhub = NewsArticle(
        "https://wire.example.com/nwa-deal?utm_source=finnhub",
        "NWA agrees to buy NWB",
        "",
        "Wire",
        AT,
        ("NWA",),
    )
    marketaux = NewsArticle(
        "https://wire.example.com/nwa-deal/",
        "NWA agrees to buy NWB",
        "",
        "Wire",
        AT,
        ("NWA", "NWB"),
    )
    retitled = NewsArticle(
        "https://other.example.com/x",
        "NWA Agrees To Buy NWB!",
        "",
        "Other",
        AT + timedelta(hours=3),
        ("NWB",),
    )

    async with sessions() as s, s.begin():
        first = await NewsWriter(s).write(_result("finnhub", finnhub), ids)
    async with sessions() as s, s.begin():
        second = await NewsWriter(s).write(_result("marketaux", marketaux, retitled), ids)

    assert first == NewsWriteReport(inserted=1)
    assert second == NewsWriteReport(duplicates=2)
    async with engine.connect() as conn:
        articles = (
            await conn.execute(
                select(func.count()).where(news_articles.c.title_key == "nwa agrees to buy nwb")
            )
        ).scalar_one()
        mentioned = (
            await conn.execute(
                select(func.count())
                .select_from(news_mentions)
                .where(news_mentions.c.instrument_id.in_([ids["NWA"], ids["NWB"]]))
            )
        ).scalar_one()
    assert articles == 1
    assert mentioned == 2  # NWA and NWB merged onto the single article
