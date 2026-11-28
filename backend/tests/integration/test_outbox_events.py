import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.db import create_session_factory
from copilot.repositories.outbox import Outbox
from copilot.services.events import tail_events

NOW = datetime(2025, 5, 16, 22, tzinfo=UTC)


async def no_sleep(_: float) -> None:
    await asyncio.sleep(0)


async def collect(engine: AsyncEngine, last_id: int | None) -> list[Any]:
    events = []
    async for event in tail_events(
        create_session_factory(engine), last_id, poll_seconds=0, max_seconds=0, sleep=no_sleep
    ):
        if event is not None:
            events.append(event)
    return events


async def test_event_commits_with_the_change_or_not_at_all(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s:
        start = await Outbox(s).last_id()

    async with sessions() as s, s.begin():
        await s.execute(text("SELECT 1"))  # stands in for the data change
        committed = await Outbox(s).add("signals_updated", {"as_of_date": "2025-05-15"})

    async def crash_before_commit() -> None:
        async with sessions() as s, s.begin():
            await Outbox(s).add("signals_updated", {"as_of_date": "2025-05-16"})
            raise RuntimeError("crash before commit")

    with pytest.raises(RuntimeError, match="crash"):
        await crash_before_commit()

    events = await collect(engine, start)
    assert [(e.id, e.payload) for e in events] == [(committed, {"as_of_date": "2025-05-15"})]


async def test_crash_after_commit_still_delivers_on_reconnect(engine: AsyncEngine) -> None:
    """Nothing tracks delivery: a client that saw ``seen`` resumes after it."""
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        seen = await Outbox(s).add("signals_updated", {"as_of_date": "2025-05-14"})
    # The worker commits and dies here; no relay ever ran.
    async with sessions() as s, s.begin():
        missed = await Outbox(s).add("signals_updated", {"as_of_date": "2025-05-15"})

    assert [e.id for e in await collect(engine, seen)] == [missed]
    assert [e.id for e in await collect(engine, seen)] == [missed]  # at least once: again
    assert await collect(engine, None) == []  # a new client starts at the end of the log


async def test_events_endpoint_resumes_after_last_event_id(
    engine: AsyncEngine, api_factory: Any
) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        seen = await Outbox(s).add("signals_updated", {"as_of_date": "2025-05-14"})
        newer = await Outbox(s).add("signals_updated", {"as_of_date": "2025-05-15"})
    app = api_factory(NOW, events_poll_seconds=0.01, events_max_stream_seconds=0.05)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        resumed = await c.get("/v1/events", headers={"Last-Event-ID": str(seen)})
        fresh = await c.get("/v1/events")

    assert resumed.headers["content-type"].startswith("text/event-stream")
    blocks = [b for b in resumed.text.split("\n\n") if b.startswith("id: ")]
    assert len(blocks) == 1
    lines = dict(line.split(": ", 1) for line in blocks[0].splitlines())
    assert (lines["id"], lines["event"]) == (str(newer), "signals_updated")
    assert json.loads(lines["data"])["as_of_date"] == "2025-05-15"
    assert resumed.text.startswith("retry: 10\n\n")
    assert "id: " not in fresh.text  # history is not replayed to new clients
