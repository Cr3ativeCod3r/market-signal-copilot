from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.instruments import Instrument
from copilot.infra.db import create_session_factory
from copilot.ingestion.events import store_events
from copilot.ports.filings import CorporateEvent
from copilot.repositories.instruments import InstrumentRepository


async def test_events_are_stored_once(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        repo = InstrumentRepository(s)
        await repo.upsert([Instrument(symbol="EVT", name="Evt", cik=42)])
        ids = await repo.ids_by_symbol()
    event = CorporateEvent(
        "0000000042-25-000001", "EVT", "8-K", ("2.02",), datetime(2025, 1, 30, tzinfo=UTC), "u"
    )

    async with sessions() as s, s.begin():
        first = await store_events(s, [event], ids)
    async with sessions() as s, s.begin():
        second = await store_events(s, [event], ids)

    assert (first, second) == (1, 0)
