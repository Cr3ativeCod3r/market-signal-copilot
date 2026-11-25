"""Point-in-time reads of scored news."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.features.sentiment import ScoredArticle
from copilot.infra.tables import instruments, news_articles, news_mentions, sentiment_scores


class NewsReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def scored_as_of(
        self, symbol: str, since: datetime, as_of: datetime, model_version: str
    ) -> list[ScoredArticle]:
        """Scored articles mentioning ``symbol`` that we knew about at ``as_of``."""
        rows = await self._session.execute(
            select(news_articles.c.published_at, news_articles.c.known_at, sentiment_scores.c.score)
            .join(news_mentions, news_mentions.c.article_id == news_articles.c.id)
            .join(instruments, instruments.c.id == news_mentions.c.instrument_id)
            .join(sentiment_scores, sentiment_scores.c.article_id == news_articles.c.id)
            .where(
                instruments.c.symbol == symbol,
                sentiment_scores.c.model_version == model_version,
                news_articles.c.known_at <= as_of,
                news_articles.c.published_at.between(since, as_of),
            )
        )
        return [ScoredArticle(r.published_at, r.known_at, float(r.score)) for r in rows]
