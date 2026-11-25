"""Re-parse stored provider payloads (DDIA ch. 5: data outlives code).

When a parser bug is fixed or a provider format changes, history is
rebuilt from ``raw.provider_payloads`` without spending a single API
call. Bars that come out different are appended as revisions; identical
ones are left alone (the writer is idempotent).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.adapters import tiingo, yahoo
from copilot.domain.calendar import NyseCalendar
from copilot.infra.tables import provider_payloads
from copilot.ingestion.writer import BarWriter, WriteReport
from copilot.ports.market_data import DailyBar, FetchResult


@dataclass(frozen=True, slots=True)
class Parser:
    version: int
    parse: Callable[[str, Any], list[DailyBar]]


PARSERS: dict[str, Parser] = {
    "tiingo": Parser(tiingo.PARSER_VERSION, tiingo.parse_daily),
    "yfinance": Parser(yahoo.PARSER_VERSION, yahoo.parse_records),
}


async def reparse_outdated(
    session: AsyncSession,
    instrument_ids: dict[str, int],
    today: date,
    parsers: dict[str, Parser] = PARSERS,
) -> WriteReport:
    """Re-parse every payload whose parser version is older than the current one."""
    totals = WriteReport()
    writer = BarWriter(session, NyseCalendar())
    for source, parser in parsers.items():
        rows = await session.execute(
            select(provider_payloads).where(
                provider_payloads.c.source == source,
                provider_payloads.c.parser_version < parser.version,
            )
        )
        for row in rows.mappings().all():
            symbol = row["request_params"]["symbol"]
            result = FetchResult(
                source=source,
                endpoint=row["endpoint"],
                parser_version=parser.version,
                bars=parser.parse(symbol, row["payload"]),
                payload=row["payload"],
                request_params=row["request_params"],
            )
            report = await writer.write(result, instrument_ids, today, payload_id=row["id"])
            await session.execute(
                provider_payloads.update()
                .where(provider_payloads.c.id == row["id"])
                .values(parser_version=parser.version)
            )
            totals = WriteReport(
                inserted=totals.inserted + report.inserted,
                revised=totals.revised + report.revised,
                unchanged=totals.unchanged + report.unchanged,
                quarantined=totals.quarantined + report.quarantined,
            )
    return totals
