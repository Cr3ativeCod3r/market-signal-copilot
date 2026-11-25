from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.infra.tables import news_articles, news_mentions, sentiment_scores
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.news import NewsReader

PUBLISHED = datetime(2025, 3, 3, 14, tzinfo=UTC)


async def test_article_fetched_late_is_invisible_before_known_at(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol="NRD", name="Nrd")])
        iid = (await repo.ids_by_symbol())["NRD"]
    known_at = PUBLISHED + timedelta(days=2)  # we only fetched it two days later
    async with engine.begin() as conn:
        article_id = (
            await conn.execute(
                news_articles.insert()
                .values(
                    url_hash="nrd-late",
                    title_key="nrd late",
                    url="https://x/nrd",
                    title="NRD late story",
                    published_at=PUBLISHED,
                    source="finnhub",
                    known_at=known_at,
                )
                .returning(news_articles.c.id)
            )
        ).scalar_one()
        await conn.execute(news_mentions.insert().values(article_id=article_id, instrument_id=iid))
        await conn.execute(
            sentiment_scores.insert().values(
                article_id=article_id,
                model_version="m",
                label="positive",
                positive=0.9,
                negative=0.05,
                neutral=0.05,
                score=0.85,
            )
        )

    async def visible(as_of: datetime) -> int:
        async with sessions() as s:
            items = await NewsReader(s).scored_as_of(
                "NRD", PUBLISHED - timedelta(days=7), as_of, "m"
            )
        return len(items)

    assert await visible(PUBLISHED + timedelta(days=1)) == 0  # published, but not yet known
    assert await visible(known_at) == 1
