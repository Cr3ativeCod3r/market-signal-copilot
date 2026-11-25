"""Persistence for the feature store (derived.features)."""

from collections.abc import Mapping, Sequence
from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.features.build import FEATURE_SET_VERSION, PIPELINE_VERSION, FeatureRow
from copilot.infra.tables import features

_CHUNK = 2_000


class FeatureWriter:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def write(
        self,
        rows: Sequence[FeatureRow],
        instrument_ids: Mapping[str, int],
        *,
        input_snapshot_ids: Mapping[str, str],
        knowledge_cutoff: datetime,
    ) -> int:
        """Insert rows not stored yet. Idempotent. Returns how many were new."""
        records = [
            {
                "instrument_id": instrument_ids[r.symbol],
                "as_of_date": r.as_of_date,
                "feature_set_version": FEATURE_SET_VERSION,
                "version": 1,
                "values": r.values,
                "pipeline_version": PIPELINE_VERSION,
                "input_snapshot_id": input_snapshot_ids[r.symbol],
                "knowledge_cutoff": knowledge_cutoff,
            }
            for r in rows
        ]
        inserted = 0
        for start in range(0, len(records), _CHUNK):
            result = await self._session.execute(
                insert(features)
                .values(records[start : start + _CHUNK])
                .on_conflict_do_nothing()
                .returning(features.c.as_of_date)
            )
            inserted += len(result.all())
        return inserted
