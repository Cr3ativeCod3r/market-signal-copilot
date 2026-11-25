"""Seed raw tables with deterministic synthetic history for pipeline tests."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.infra.tables import (
    macro_observations,
    news_articles,
    news_mentions,
    price_bars,
    sentiment_scores,
)
from copilot.repositories.instruments import InstrumentRepository

MODEL = "test-model@1"
CAL = NyseCalendar()


async def seed_instruments(engine: AsyncEngine, symbols: Sequence[str]) -> dict[str, int]:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol=x, name=x, sector="Tech") for x in symbols])
        ids = await repo.ids_by_symbol()
    return {x: ids[x] for x in symbols}


def price_path(seed: int, n: int, drift: float = 0.0003) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(drift, 0.015, n)))


async def seed_bars(
    engine: AsyncEngine,
    ids: dict[str, int],
    start: date,
    end: date,
    known_at: datetime,
    *,
    closes: dict[str, np.ndarray] | None = None,
) -> list[date]:
    days = CAL.sessions(start, end)
    rows = []
    for i, (symbol, instrument_id) in enumerate(ids.items()):
        path = closes[symbol] if closes else price_path(i + 1, len(days))
        for day, close in zip(days, path, strict=True):
            rows.append(
                {
                    "instrument_id": instrument_id,
                    "bar_date": day,
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "adj_close": close,
                    "volume": 1_000_000,
                    "source": "tiingo",
                    "known_at": known_at,
                }
            )
    async with engine.begin() as conn:
        for chunk in range(0, len(rows), 5_000):
            await conn.execute(price_bars.insert(), rows[chunk : chunk + 5_000])
    return days


async def seed_article(
    engine: AsyncEngine,
    instrument_id: int,
    key: str,
    published_at: datetime,
    known_at: datetime,
    score: float,
) -> None:
    async with engine.begin() as conn:
        article_id = (
            await conn.execute(
                news_articles.insert()
                .values(
                    url_hash=key,
                    title_key=key,
                    url=f"https://news/{key}",
                    title=key,
                    published_at=published_at,
                    source="finnhub",
                    known_at=known_at,
                )
                .returning(news_articles.c.id)
            )
        ).scalar_one()
        await conn.execute(
            news_mentions.insert().values(article_id=article_id, instrument_id=instrument_id)
        )
        label = "positive" if score > 0 else "negative"
        await conn.execute(
            sentiment_scores.insert().values(
                article_id=article_id,
                model_version=MODEL,
                label=label,
                positive=max(score, 0),
                negative=max(-score, 0),
                neutral=0,
                score=score,
            )
        )


async def seed_macro(
    engine: AsyncEngine,
    series: str,
    values: dict[date, float],
    known_at: datetime,
    *,
    lag_days: int = 1,
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            insert(macro_observations).on_conflict_do_nothing(),  # series are shared by tests
            [
                {
                    "series_id": series,
                    "observation_date": day,
                    "vintage_date": day + timedelta(days=lag_days),
                    "value": value,
                    "source": "fred",
                    "known_at": known_at,
                }
                for day, value in values.items()
            ],
        )


async def reset_macro(engine: AsyncEngine) -> None:
    """Macro series are global, so tests that seed them start from an empty table."""
    async with engine.begin() as conn:
        await conn.execute(macro_observations.delete())
