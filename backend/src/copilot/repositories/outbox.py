"""The transactional outbox (app.outbox): written with a change, tailed like a log."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import outbox


@dataclass(frozen=True, slots=True)
class OutboxEvent:
    id: int
    event_type: str
    payload: dict[str, Any]
    created_at: datetime


class Outbox:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, event_type: str, payload: dict[str, Any]) -> int:
        """Record an event in the caller's transaction: it commits or rolls back with it."""
        event_id: int = (
            await self._session.execute(
                outbox.insert()
                .values(event_type=event_type, payload=payload)
                .returning(outbox.c.id)
            )
        ).scalar_one()
        return event_id

    async def after(self, last_id: int, limit: int) -> list[OutboxEvent]:
        """Events with an id above ``last_id``, oldest first."""
        rows = await self._session.execute(
            select(outbox).where(outbox.c.id > last_id).order_by(outbox.c.id).limit(limit)
        )
        return [OutboxEvent(**r._mapping) for r in rows]

    async def last_id(self) -> int:
        value: int | None = (await self._session.execute(select(func.max(outbox.c.id)))).scalar()
        return value or 0
