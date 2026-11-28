"""Tail the outbox for a client: at-least-once change notifications.

Each SSE connection reads the outbox like a log, from the last event id
it saw. There is no separate relay process and nothing marks an event
as sent, so a crash anywhere (worker, API, client) loses nothing: the
next connection resumes from its ``Last-Event-ID`` and gets every event
committed since. The price is that a client can see an event twice
(after a reconnect), so handlers must be idempotent; refetching a query
is.
"""

import time
from collections.abc import AsyncIterator, Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.repositories.outbox import Outbox, OutboxEvent

BATCH = 100


async def tail_events(
    sessions: async_sessionmaker[AsyncSession],
    last_id: int | None,
    *,
    poll_seconds: float,
    max_seconds: float,
    sleep: Callable[[float], Awaitable[object]],
) -> AsyncIterator[OutboxEvent | None]:
    """Events after ``last_id`` until ``max_seconds`` pass; None marks an idle poll.

    Without ``last_id`` the stream starts at the current end of the log:
    a new client wants news, not history.
    """
    deadline = time.monotonic() + max_seconds
    if last_id is None:
        async with sessions() as s:
            last_id = await Outbox(s).last_id()
    while True:
        async with sessions() as s:
            batch = await Outbox(s).after(last_id, BATCH)
        for event in batch:
            last_id = event.id
            yield event
        if len(batch) == BATCH:
            continue  # more waiting: no pause
        if time.monotonic() >= deadline:
            return
        yield None
        await sleep(poll_seconds)
