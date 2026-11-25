from datetime import UTC, date, datetime

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.cli import backfill
from copilot.domain.calendar import NyseCalendar
from copilot.domain.instruments import Instrument
from copilot.infra.clock import FixedClock
from copilot.infra.db import create_session_factory
from copilot.infra.tables import instruments, price_bars
from copilot.jobs.fencing import LeaseManager
from copilot.jobs.runner import RunOutcome
from copilot.repositories.instruments import InstrumentRepository
from copilot.services.ingestion import IngestionService
from tests.integration.test_ingestion_service import FakeProvider


async def test_backfill_three_tickers_one_year(engine: AsyncEngine, redis: Redis) -> None:
    sessions = create_session_factory(engine)
    symbols = ["BFA", "BFB", "BFC"]
    async with sessions() as s, s.begin():
        await InstrumentRepository(s).upsert([Instrument(symbol=x, name=x) for x in symbols])
    service = IngestionService(
        sessions,
        FakeProvider(),
        LeaseManager(redis, sessions),
        NyseCalendar(),
        FixedClock(datetime(2025, 1, 10, tzinfo=UTC)),
    )

    outcome = await backfill(service, symbols, date(2024, 1, 1), date(2024, 12, 31))

    assert outcome is RunOutcome.SUCCEEDED
    async with engine.connect() as conn:
        count = (
            await conn.execute(
                select(func.count())
                .select_from(price_bars.join(instruments))
                .where(instruments.c.symbol.in_(symbols))
            )
        ).scalar_one()
    assert count == 3 * 252  # 252 NYSE sessions in 2024
