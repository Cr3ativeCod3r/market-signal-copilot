"""Persistence for daily signals (derived.signals)."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import signals

_KEY = ("instrument_id", "as_of_date", "model_version")
_CHUNK = 2_000


class SignalWriter:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def write(self, rows: Sequence[dict[str, Any]]) -> int:
        """Insert signals; refresh one built from a newer feature version or pipeline.

        Rerunning on the same features changes nothing (idempotent). A
        corrected feature row (late data, higher version) refreshes its
        signal, and so does a new pipeline version (e.g. one that adds risk).
        Returns how many rows were inserted or refreshed.
        """
        written = 0
        for start in range(0, len(rows), _CHUNK):
            stmt = insert(signals).values(list(rows[start : start + _CHUNK]))
            stmt = stmt.on_conflict_do_update(
                index_elements=list(_KEY),
                set_={c: stmt.excluded[c] for c in rows[0] if c not in _KEY},
                where=(signals.c.feature_version < stmt.excluded.feature_version)
                | (signals.c.pipeline_version != stmt.excluded.pipeline_version),
            )
            result = await self._session.execute(stmt.returning(signals.c.as_of_date))
            written += len(result.all())
        return written
