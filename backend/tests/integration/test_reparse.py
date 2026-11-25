import json
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.adapters.tiingo import parse_daily
from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.infra.tables import price_bars, provider_payloads
from copilot.ingestion.reparse import Parser, reparse_outdated
from copilot.ingestion.writer import WriteReport
from copilot.ports.market_data import DailyBar
from copilot.repositories.instruments import InstrumentRepository

PAYLOAD = json.loads((Path(__file__).parents[1] / "fixtures/tiingo/brk_b_2025-01.json").read_text())


def buggy_v1(symbol: str, payload: Any) -> list[DailyBar]:
    """Version 1 mistakenly stored the open as the close."""
    return [
        DailyBar(b.symbol, b.bar_date, b.open, b.high, b.low, b.open, b.adj_close, b.volume)
        for b in parse_daily(symbol, payload)
    ]


async def test_parser_fix_rebuilds_history_without_refetching(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol="BRK.B", name="Berkshire")])
        ids = await repo.ids_by_symbol()
        await s.execute(
            provider_payloads.insert().values(
                source="tiingo",
                endpoint="/tiingo/daily/BRK-B/prices",
                request_params={"symbol": "BRK.B"},
                payload=PAYLOAD,
                parser_version=0,
            )
        )

    today = date(2025, 2, 1)
    async with sessions() as s, s.begin():
        first = await reparse_outdated(s, ids, today, {"tiingo": Parser(1, buggy_v1)})
    async with sessions() as s, s.begin():
        fixed = await reparse_outdated(s, ids, today, {"tiingo": Parser(2, parse_daily)})
    async with sessions() as s, s.begin():
        again = await reparse_outdated(s, ids, today, {"tiingo": Parser(2, parse_daily)})

    assert first == WriteReport(inserted=2)
    assert fixed == WriteReport(revised=2)  # corrected closes appended as revisions
    assert again == WriteReport()  # nothing outdated left

    async with engine.connect() as conn:
        closes = (
            (
                await conn.execute(
                    select(price_bars.c.close)
                    .where(
                        price_bars.c.instrument_id == ids["BRK.B"],
                        price_bars.c.bar_date == date(2025, 1, 2),
                    )
                    .order_by(price_bars.c.known_at)
                )
            )
            .scalars()
            .all()
        )
    assert [float(c) for c in closes] == [453.0, 452.5]
