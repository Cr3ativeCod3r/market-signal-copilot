from dataclasses import replace
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.infra.tables import price_bars, quarantine
from copilot.ingestion.writer import BarWriter, WriteReport
from copilot.ports.market_data import DailyBar, FetchResult
from copilot.repositories.instruments import InstrumentRepository

D1, D2 = date(2025, 1, 2), date(2025, 1, 3)
TODAY = date(2025, 1, 10)


def _result(symbol: str, *bars: DailyBar) -> FetchResult:
    return FetchResult("tiingo", "eod", 1, list(bars), payload=[{"raw": True}])


def _bar(symbol: str, day: date, close: float = 11.0) -> DailyBar:
    return DailyBar(symbol, day, 10, 12, 9, close, close, 1000)


async def _setup(engine: AsyncEngine, symbol: str) -> dict[str, int]:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol=symbol, name=symbol)])
        return await repo.ids_by_symbol()


async def _write(engine: AsyncEngine, ids: dict[str, int], result: FetchResult) -> WriteReport:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        return await BarWriter(s, NyseCalendar()).write(result, ids, TODAY)


async def _count(engine: AsyncEngine, iid: int) -> int:
    async with engine.connect() as conn:
        stmt = select(func.count()).where(price_bars.c.instrument_id == iid)
        return (await conn.execute(stmt)).scalar_one()


async def test_rerun_is_idempotent(engine: AsyncEngine) -> None:
    ids = await _setup(engine, "IDEMP")
    result = _result("IDEMP", _bar("IDEMP", D1), _bar("IDEMP", D2))

    first = await _write(engine, ids, result)
    second = await _write(engine, ids, result)

    assert first == WriteReport(inserted=2)
    assert second == WriteReport(unchanged=2)
    assert await _count(engine, ids["IDEMP"]) == 2


async def test_revision_is_a_new_row_not_an_update(engine: AsyncEngine) -> None:
    ids = await _setup(engine, "REVISE")
    await _write(engine, ids, _result("REVISE", _bar("REVISE", D1, close=11.0)))

    report = await _write(engine, ids, _result("REVISE", _bar("REVISE", D1, close=11.5)))

    assert report == WriteReport(revised=1)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(price_bars.c.close, price_bars.c.known_at)
                .where(price_bars.c.instrument_id == ids["REVISE"])
                .order_by(price_bars.c.known_at)
            )
        ).all()
    assert [float(r.close) for r in rows] == [11.0, 11.5]
    assert rows[0].known_at < rows[1].known_at


async def test_invalid_bars_go_to_quarantine(engine: AsyncEngine) -> None:
    ids = await _setup(engine, "QUAR")
    broken = replace(_bar("QUAR", D2), high=1)

    report = await _write(engine, ids, _result("QUAR", _bar("QUAR", D1), broken))

    assert report == WriteReport(inserted=1, quarantined=1)
    async with engine.connect() as conn:
        reason = (
            await conn.execute(
                select(quarantine.c.reason).where(quarantine.c.record["symbol"].astext == "QUAR")
            )
        ).scalar_one()
    assert "high_below_low" in reason


async def test_missing_prices_from_yfinance_are_quarantined_not_fatal(engine: AsyncEngine) -> None:
    import numpy as np
    import pandas as pd

    from copilot.adapters.yahoo import parse_records, to_records

    frame = pd.DataFrame(
        {
            "Open": [10.0, np.nan],
            "High": [12.0, np.nan],
            "Low": [9.0, np.nan],
            "Close": [11.0, np.nan],
            "Adj Close": [11.0, np.nan],
            "Volume": [1000, np.nan],
        },
        index=pd.to_datetime([D1, D2]),
    )
    payload = to_records(frame)
    result = FetchResult("yfinance", "history", 1, parse_records("NANX", payload), payload)
    ids = await _setup(engine, "NANX")

    report = await _write(engine, ids, result)  # used to fail: NaN isn't valid JSON

    assert (report.inserted, report.quarantined) == (1, 1)
    assert payload[1]["close"] is None
    async with engine.connect() as conn:
        record = (
            await conn.execute(
                select(quarantine.c.record).where(quarantine.c.record["symbol"].astext == "NANX")
            )
        ).scalar_one()
    assert record["close"] is None
