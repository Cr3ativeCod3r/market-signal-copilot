"""Point-in-time reads of scored news."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.features.sentiment import ScoredArticle
from copilot.infra.tables import instruments, news_articles, news_mentions, sentiment_scores


@dataclass(frozen=True, slots=True)
class Headline:
    title: str
    publisher: str | None
    published_at: datetime
    label: str
    score: float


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

    async def headlines_as_of(
        self, symbol: str, since: datetime, as_of: datetime, model_version: str
    ) -> list[Headline]:
        """Scored headlines mentioning ``symbol`` known at ``as_of``, newest first."""
        rows = await self._session.execute(
            select(
                news_articles.c.title,
                news_articles.c.publisher,
                news_articles.c.published_at,
                sentiment_scores.c.label,
                sentiment_scores.c.score,
            )
            .join(news_mentions, news_mentions.c.article_id == news_articles.c.id)
            .join(instruments, instruments.c.id == news_mentions.c.instrument_id)
            .join(sentiment_scores, sentiment_scores.c.article_id == news_articles.c.id)
            .where(
                instruments.c.symbol == symbol,
                sentiment_scores.c.model_version == model_version,
                news_articles.c.known_at <= as_of,
                news_articles.c.published_at.between(since, as_of),
            )
            .order_by(news_articles.c.published_at.desc(), news_articles.c.id.desc())
        )
        return [
            Headline(r.title, r.publisher, r.published_at, r.label, float(r.score)) for r in rows
        ]

    async def watermark(self, model_version: str, known_by: datetime) -> datetime | None:
        """Newest ``known_at`` among scored articles we had at ``known_by``.

        News for a session counts as complete once a fetch ran after its close.
        """
        value: datetime | None = (
            await self._session.execute(
                select(func.max(news_articles.c.known_at))
                .join(sentiment_scores, sentiment_scores.c.article_id == news_articles.c.id)
                .where(
                    sentiment_scores.c.model_version == model_version,
                    news_articles.c.known_at <= known_by,
                )
            )
        ).scalar()
        return value
