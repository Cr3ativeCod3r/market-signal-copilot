from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.db import create_session_factory
from copilot.infra.tables import news_articles, sentiment_scores
from copilot.pipelines.sentiment import score_pending_news
from copilot.ports.sentiment import SentimentScore


class KeywordModel:
    name = "keyword"

    def __init__(self, version: str) -> None:
        self.version = version
        self.seen: list[str] = []

    def score(self, texts: list[str]) -> list[SentimentScore]:
        self.seen += texts
        return [
            SentimentScore("positive", 0.8, 0.1, 0.1)
            if "beats" in t
            else SentimentScore("negative", 0.1, 0.8, 0.1)
            for t in texts
        ]


async def test_scores_each_article_once_per_model_version(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            news_articles.insert(),
            [
                {
                    "url_hash": f"sent-{i}",
                    "title_key": f"k{i}",
                    "url": f"https://x/{i}",
                    "title": title,
                    "summary": "",
                    "published_at": datetime(2025, 1, 2, tzinfo=UTC),
                    "source": "finnhub",
                }
                for i, title in enumerate(["SENTX beats estimates", "SENTX misses badly"])
            ],
        )
    sessions = create_session_factory(engine)
    v1 = KeywordModel("kw@1")

    first = await score_pending_news(sessions, v1)
    again = await score_pending_news(sessions, v1)
    v2_count = await score_pending_news(sessions, KeywordModel("kw@2"))

    assert first >= 2  # other tests may have left unscored articles too
    assert again == 0
    assert v2_count == first  # a new version scores alongside, never overwrites
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(news_articles.c.title, sentiment_scores.c.score)
                .join(sentiment_scores)
                .where(sentiment_scores.c.model_version == "kw@1")
                .where(news_articles.c.title.like("SENTX%"))
                .order_by(news_articles.c.title)
            )
        ).all()
    assert [(t, round(s, 2)) for t, s in rows] == [
        ("SENTX beats estimates", 0.7),
        ("SENTX misses badly", -0.7),
    ]
