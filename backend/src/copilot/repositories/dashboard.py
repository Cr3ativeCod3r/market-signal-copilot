"""The signal dashboard read model: refresh and paged reads."""

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import signal_dashboard as view


async def refresh_dashboard(session: AsyncSession) -> None:
    """Recompute derived.signal_dashboard without blocking readers.

    CONCURRENTLY builds the new contents next to the old ones and swaps the
    differences in, so API reads keep working during the refresh.
    """
    await session.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY derived.signal_dashboard"))


class DashboardReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def latest_session(self, model_version: str) -> date | None:
        stmt = select(func.max(view.c.as_of_date)).where(view.c.model_version == model_version)
        latest: date | None = (await self._session.execute(stmt)).scalar_one_or_none()
        return latest

    async def latest_for_symbol(self, symbol: str, model_version: str) -> dict[str, Any] | None:
        """The newest signal row for one symbol, or None if it has none."""
        stmt = (
            select(view)
            .where(view.c.symbol == symbol, view.c.model_version == model_version)
            .order_by(view.c.as_of_date.desc())
            .limit(1)
        )
        row = (await self._session.execute(stmt)).mappings().first()
        return dict(row) if row else None

    async def page(
        self,
        *,
        as_of_date: date,
        model_version: str,
        limit: int,
        direction: str | None = None,
        after: tuple[float, str] | None = None,
    ) -> Sequence[dict[str, Any]]:
        """One page of a session's signals, best score first, symbol as tie-breaker.

        Keyset pagination: ``after`` is the (score, symbol) of the last row
        already returned. Unlike OFFSET, a page costs the same however deep
        it is, and rows don't shift between pages when the list is long.
        """
        stmt = select(view).where(
            view.c.as_of_date == as_of_date, view.c.model_version == model_version
        )
        if direction is not None:
            stmt = stmt.where(view.c.direction == direction)
        if after is not None:
            score, symbol = after
            stmt = stmt.where(
                or_(view.c.score < score, and_(view.c.score == score, view.c.symbol > symbol))
            )
        stmt = stmt.order_by(view.c.score.desc(), view.c.symbol).limit(limit)
        rows = (await self._session.execute(stmt)).mappings().all()
        return [dict(r) for r in rows]
