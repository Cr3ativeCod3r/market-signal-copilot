"""The SQL reader must agree with the point-in-time specification."""

import random
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.instruments import Instrument
from copilot.domain.point_in_time import Fact, select_as_of
from copilot.infra.db import create_session_factory
from copilot.infra.tables import price_bars
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.prices import PriceReader

BASE = datetime(2025, 1, 1, tzinfo=UTC)
SYMBOLS = ["PITA", "PITB"]


async def test_sql_matches_specification_on_random_history(engine: AsyncEngine) -> None:
    rng = random.Random(42)
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol=x, name=x) for x in SYMBOLS])
        ids = await repo.ids_by_symbol()

    facts, rows = [], []
    for _ in range(200):
        symbol = rng.choice(SYMBOLS)
        day = date(2025, 1, 2) + timedelta(days=rng.randint(0, 20))
        known = BASE + timedelta(hours=rng.randint(0, 30 * 24), microseconds=rng.randint(0, 10**6))
        source = rng.choice(["tiingo", "yfinance"])
        close = round(rng.uniform(10, 20), 4)
        facts.append(Fact(symbol, day, known, source, close))
        rows.append(
            {
                "instrument_id": ids[symbol],
                "bar_date": day,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "adj_close": close,
                "volume": 1,
                "source": source,
                "known_at": known,
            }
        )
    async with engine.begin() as conn:
        await conn.execute(price_bars.insert(), rows)

    for _ in range(25):
        as_of = BASE + timedelta(hours=rng.randint(0, 32 * 24))
        async with sessions() as s:
            frame = await PriceReader(s).bars_as_of(
                SYMBOLS, date(2025, 1, 1), date(2025, 2, 1), as_of
            )
        got = {(r.symbol, r.bar_date): (r.source, r.close) for r in frame.itertuples()}
        expected = {k: (f.source, f.value) for k, f in select_as_of(facts, as_of).items()}
        assert got == expected, as_of
