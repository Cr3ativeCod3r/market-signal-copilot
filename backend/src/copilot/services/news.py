"""News ingestion: fetch company news per symbol and append new stories (idempotent)."""

from collections.abc import Sequence
from datetime import date

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.ingestion.news import NewsWriter
from copilot.ports.errors import ProviderError
from copilot.ports.news import NewsProvider
from copilot.repositories.instruments import InstrumentRepository

log = structlog.get_logger()


async def ingest_news(
    sessions: async_sessionmaker[AsyncSession],
    provider: NewsProvider,
    symbols: Sequence[str],
    start: date,
    end: date,
) -> dict[str, int]:
    """Returns totals. A failing symbol is logged and skipped, not fatal."""
    async with sessions() as s:
        ids = await InstrumentRepository(s).ids_by_symbol()
    totals = {"inserted": 0, "duplicates": 0, "failed": 0}
    for symbol in (x for x in symbols if x in ids):
        try:
            result = await provider.fetch_company_news(symbol, start, end)
        except ProviderError as exc:
            totals["failed"] += 1
            log.warning("news_symbol_failed", symbol=symbol, error=str(exc))
            continue
        async with sessions() as s, s.begin():
            report = await NewsWriter(s).write(result, ids)
        totals["inserted"] += report.inserted
        totals["duplicates"] += report.duplicates
    return totals
