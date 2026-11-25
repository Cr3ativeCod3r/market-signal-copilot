from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.tables import news_articles

ARTICLE = {
    "url_hash": "h1",
    "title_key": "apple beats estimates",
    "url": "https://example.com/a",
    "title": "Apple beats estimates",
    "published_at": datetime(2025, 1, 2, 13, tzinfo=UTC),
    "source": "finnhub",
}


async def test_same_url_is_stored_once(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(news_articles.insert().values(ARTICLE))
    async with engine.begin() as conn:
        with pytest.raises(IntegrityError, match="url_hash"):
            await conn.execute(news_articles.insert().values(ARTICLE))


async def test_empty_title_is_rejected(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        with pytest.raises(IntegrityError, match="title_not_empty"):
            await conn.execute(
                news_articles.insert().values({**ARTICLE, "url_hash": "h2", "title": " "})
            )
