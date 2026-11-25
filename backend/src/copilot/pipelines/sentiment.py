"""Score unscored news with the current sentiment model (derived data, DDIA ch. 1).

Scores are keyed by (article, model_version). A new model version is
scored alongside the old one instead of overwriting it, and dropping
``derived.sentiment_scores`` loses nothing that can't be recomputed.
"""

import asyncio

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.infra.tables import news_articles, sentiment_scores
from copilot.ports.sentiment import SentimentModel


def article_text(title: str, summary: str) -> str:
    return f"{title}. {summary}".strip() if summary else title


async def score_pending_news(
    sessions: async_sessionmaker[AsyncSession], model: SentimentModel, batch_size: int = 256
) -> int:
    """Score every article that has no score for ``model.version``. Returns the count."""
    total = 0
    while True:
        async with sessions() as s:
            scored = select(sentiment_scores.c.article_id).where(
                sentiment_scores.c.model_version == model.version
            )
            pending = (
                await s.execute(
                    select(news_articles.c.id, news_articles.c.title, news_articles.c.summary)
                    .where(news_articles.c.id.not_in(scored))
                    .order_by(news_articles.c.id)
                    .limit(batch_size)
                )
            ).all()
        if not pending:
            return total

        texts = [article_text(r.title, r.summary) for r in pending]
        scores = await asyncio.to_thread(model.score, texts)
        rows = [
            {
                "article_id": r.id,
                "model_version": model.version,
                "label": sc.label,
                "positive": sc.positive,
                "negative": sc.negative,
                "neutral": sc.neutral,
                "score": sc.score,
            }
            for r, sc in zip(pending, scores, strict=True)
        ]
        async with sessions() as s, s.begin():
            await s.execute(insert(sentiment_scores).values(rows).on_conflict_do_nothing())
        total += len(rows)
