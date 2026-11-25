import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.tables import instruments, price_bars, provider_payloads


async def _instrument(engine: AsyncEngine, symbol: str) -> int:
    async with engine.begin() as conn:
        return (
            await conn.execute(
                instruments.insert()
                .values(symbol=symbol, name=symbol, is_etf=False)
                .returning(instruments.c.id)
            )
        ).scalar_one()


def _bar(instrument_id: int, **overrides: Any) -> dict[str, Any]:
    bar = {
        "instrument_id": instrument_id,
        "bar_date": date(2025, 1, 2),
        "open": 10,
        "high": 12,
        "low": 9,
        "close": 11,
        "adj_close": 11,
        "volume": 1000,
        "source": "test",
    }
    return bar | overrides


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"high": 8}, "high_low_range"),
        ({"close": 13}, "high_low_range"),
        ({"volume": -1}, "volume_non_negative"),
        ({"open": -1, "low": -2}, "prices_positive"),
    ],
)
async def test_constraints_reject_impossible_bars(
    engine: AsyncEngine, overrides: dict[str, Any], constraint: str
) -> None:
    iid = await _instrument(engine, f"BAD{uuid.uuid4().hex[:8].upper()}")
    async with engine.begin() as conn:
        with pytest.raises(IntegrityError, match=constraint):
            await conn.execute(price_bars.insert().values(_bar(iid, **overrides)))


async def test_known_at_is_assigned_by_the_database(engine: AsyncEngine) -> None:
    iid = await _instrument(engine, "KNOWNAT")
    async with engine.begin() as conn:
        payload_id = (
            await conn.execute(
                provider_payloads.insert()
                .values(source="test", endpoint="eod", payload={"x": 1}, parser_version=1)
                .returning(provider_payloads.c.id)
            )
        ).scalar_one()
        await conn.execute(price_bars.insert().values(_bar(iid, payload_id=payload_id)))
        known_at, db_now = (
            await conn.execute(
                select(price_bars.c.known_at, func.now()).where(price_bars.c.instrument_id == iid)
            )
        ).one()

    assert known_at == db_now  # same transaction -> identical timestamp
