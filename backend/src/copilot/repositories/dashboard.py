"""Maintenance of the signal dashboard read model."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def refresh_dashboard(session: AsyncSession) -> None:
    """Recompute derived.signal_dashboard without blocking readers.

    CONCURRENTLY builds the new contents next to the old ones and swaps the
    differences in, so API reads keep working during the refresh.
    """
    await session.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY derived.signal_dashboard"))
