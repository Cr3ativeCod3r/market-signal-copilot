"""Macro ingestion: fetch every vintage of each configured FRED series and append new ones."""

from collections.abc import Sequence
from datetime import date

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.ingestion.macro import MacroWriter
from copilot.ports.errors import ProviderError
from copilot.ports.macro import MacroProvider

log = structlog.get_logger()


async def ingest_macro(
    sessions: async_sessionmaker[AsyncSession],
    provider: MacroProvider,
    series: Sequence[str],
    start: date,
) -> dict[str, int]:
    """Returns new rows per series. A failing series is logged and skipped, not fatal."""
    inserted: dict[str, int] = {}
    for series_id in series:
        try:
            result = await provider.fetch_series(series_id, start)
        except ProviderError as exc:
            log.warning("macro_series_failed", series=series_id, error=str(exc))
            continue
        async with sessions() as s, s.begin():
            report = await MacroWriter(s).write(result)
        inserted[series_id] = report.inserted
        log.info("macro_series_ingested", series=series_id, inserted=report.inserted)
    return inserted
