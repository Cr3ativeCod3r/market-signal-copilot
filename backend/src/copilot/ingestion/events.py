"""Store corporate events. The accession number makes inserts idempotent."""

from collections.abc import Mapping, Sequence

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import corporate_events
from copilot.ports.filings import CorporateEvent


async def store_events(
    session: AsyncSession, events: Sequence[CorporateEvent], instrument_ids: Mapping[str, int]
) -> int:
    """Insert unseen events. Returns how many were new."""
    rows = [
        {
            "accession": e.accession,
            "instrument_id": instrument_ids[e.symbol],
            "form": e.form,
            "items": list(e.items),
            "filed_at": e.filed_at,
            "url": e.url,
        }
        for e in events
        if e.symbol in instrument_ids
    ]
    if not rows:
        return 0
    result = await session.execute(
        insert(corporate_events)
        .values(rows)
        .on_conflict_do_nothing()
        .returning(corporate_events.c.accession)
    )
    return len(result.all())
