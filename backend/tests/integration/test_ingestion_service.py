from datetime import UTC, date, datetime

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.domain.instruments import Instrument
from copilot.infra.clock import FixedClock
from copilot.infra.db import create_session_factory
from copilot.infra.tables import instruments, price_bars
from copilot.jobs.fencing import LeaseManager
from copilot.jobs.runner import RunOutcome
from copilot.ports.errors import ProviderNotFound
from copilot.ports.market_data import DailyBar, FetchResult
from copilot.repositories.instruments import InstrumentRepository
from copilot.services.ingestion import IngestionService


class FakeProvider:
    name = "tiingo"

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        if symbol == "INGMISS":
            raise ProviderNotFound(self.name, "unknown")
        bars = [
            DailyBar(symbol, d, 10, 11, 9, 10.5, 10.5, 100)
            for d in NyseCalendar().sessions(start, end)
        ]
        return FetchResult(self.name, "eod", 1, bars, payload=[])


async def test_ingests_due_session_once(engine: AsyncEngine, redis: Redis) -> None:
    sessions = create_session_factory(engine)
    symbols = ["INGA", "INGB", "INGMISS"]
    async with sessions() as s, s.begin():
        await InstrumentRepository(s).upsert([Instrument(symbol=x, name=x) for x in symbols])
    # Monday 2025-07-07 14:00 UTC: market not closed yet, Friday 4 July was a holiday.
    clock = FixedClock(datetime(2025, 7, 7, 14, tzinfo=UTC))
    service = IngestionService(
        sessions, FakeProvider(), LeaseManager(redis, sessions), NyseCalendar(), clock
    )

    assert service.due_session() == date(2025, 7, 3)
    assert await service.ingest_due_session(symbols) is RunOutcome.SUCCEEDED
    assert await service.ingest_due_session(symbols) is RunOutcome.SKIPPED

    async with engine.connect() as conn:
        stored = (
            await conn.execute(
                select(instruments.c.symbol, func.count())
                .join(price_bars, price_bars.c.instrument_id == instruments.c.id)
                .where(instruments.c.symbol.in_(symbols))
                .group_by(instruments.c.symbol)
            )
        ).all()
    assert dict(stored) == {"INGA": 1, "INGB": 1}  # missing symbol didn't stop the batch


async def test_busy_partition_is_not_entered(engine: AsyncEngine, redis: Redis) -> None:
    sessions = create_session_factory(engine)
    leases = LeaseManager(redis, sessions)
    held = await leases.acquire("eod_prices", "2030-01-02", 60)
    assert held is not None
    service = IngestionService(
        sessions, FakeProvider(), leases, NyseCalendar(), FixedClock(datetime.now(UTC))
    )

    outcome = await service.ingest(
        ["X"], date(2030, 1, 2), date(2030, 1, 2), partition_key="2030-01-02"
    )

    assert outcome is None
