"""Point-in-time reads of macro vintages."""

import hashlib
from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.macro import MacroFact
from copilot.infra.tables import macro_observations


class MacroReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def facts_known_by(
        self, series: Sequence[str], since: date, known_by: datetime
    ) -> list[MacroFact]:
        """Every vintage of ``series`` for observations from ``since`` that we had at ``known_by``.

        Vintage availability per session is applied by ``copilot.domain.macro``.
        """
        if known_by.tzinfo is None:
            raise ValueError("known_by must be timezone-aware")
        rows = await self._session.execute(
            select(
                macro_observations.c.series_id,
                macro_observations.c.observation_date,
                macro_observations.c.vintage_date,
                macro_observations.c.value,
                macro_observations.c.known_at,
            )
            .where(
                macro_observations.c.series_id.in_(series),
                macro_observations.c.observation_date >= since,
                macro_observations.c.known_at <= known_by,
            )
            .order_by("series_id", "observation_date", "vintage_date")
        )
        return [MacroFact(*r) for r in rows]


def facts_digest(facts: Sequence[MacroFact]) -> str:
    """Stable hash of the vintages read, for lineage."""
    digest = hashlib.sha256()
    for f in facts:
        digest.update(f"{f.series_id}|{f.observation_date}|{f.vintage_date}|{f.value}".encode())
    return digest.hexdigest()[:16]
