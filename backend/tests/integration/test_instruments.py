from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.infra.tables import instruments
from copilot.repositories.instruments import InstrumentRepository


async def test_upsert_is_idempotent_and_updates_changes(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    aapl = Instrument(symbol="AAPLX", name="Apple", cik=320193, sector="Technology")

    async with sessions() as s, s.begin():
        await InstrumentRepository(s).upsert(
            [aapl, aapl.__class__(symbol="SPYX", name="SPY", is_etf=True)]
        )
    async with sessions() as s, s.begin():
        first = (
            await s.execute(select(instruments.c.updated_at).where(instruments.c.symbol == "AAPLX"))
        ).scalar_one()
        await InstrumentRepository(s).upsert([aapl])  # no change -> no update
    async with sessions() as s, s.begin():
        again = (
            await s.execute(select(instruments.c.updated_at).where(instruments.c.symbol == "AAPLX"))
        ).scalar_one()
        removed = Instrument(
            symbol="AAPLX", name="Apple", cik=320193, sp500_removed=date(2030, 1, 1)
        )
        await InstrumentRepository(s).upsert([removed])
    async with sessions() as s:
        stored = await InstrumentRepository(s).get("AAPLX")

    assert first == again
    assert stored is not None
    assert stored.sp500_removed == date(2030, 1, 1)
    assert stored.sector is None  # upsert replaces with the latest snapshot


async def test_database_rejects_lowercase_symbol(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        with pytest.raises(IntegrityError, match="symbol_is_upper"):
            await conn.execute(instruments.insert().values(symbol="msft", name="x", is_etf=False))


def test_point_in_time_membership() -> None:
    inst = Instrument(
        symbol="XYZ", name="x", sp500_added=date(2010, 1, 1), sp500_removed=date(2020, 1, 1)
    )

    assert not inst.in_sp500_on(date(2009, 12, 31))
    assert inst.in_sp500_on(date(2015, 6, 1))
    assert not inst.in_sp500_on(date(2020, 1, 1))


def test_symbol_must_be_upper_case() -> None:
    with pytest.raises(ValueError, match="upper case"):
        Instrument(symbol="aapl", name="Apple")
