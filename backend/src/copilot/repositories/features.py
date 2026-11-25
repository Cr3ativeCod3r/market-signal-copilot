"""Persistence for the feature store (derived.features).

Rows are versioned, never updated (DDIA ch. 12, straggler events): when
a recomputation produces different values or completeness for a
(instrument, session), the new result is appended as the next version.
Identical results are not stored again, so reruns are idempotent.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.features.build import FEATURE_SET_VERSION, PIPELINE_VERSION, FeatureRow
from copilot.infra.tables import features, instruments

_CHUNK = 2_000


class FeatureWriter:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _latest(
        self, instrument_ids: Sequence[int], dates: Sequence[date]
    ) -> dict[tuple[int, date], tuple[int, dict[str, Any], tuple[str, ...]]]:
        newest = (
            select(
                features.c.instrument_id,
                features.c.as_of_date,
                func.max(features.c.version).label("version"),
            )
            .where(
                features.c.instrument_id.in_(instrument_ids),
                features.c.as_of_date.between(min(dates), max(dates)),
                features.c.feature_set_version == FEATURE_SET_VERSION,
            )
            .group_by(features.c.instrument_id, features.c.as_of_date)
            .subquery()
        )
        rows = await self._session.execute(
            select(
                features.c.instrument_id,
                features.c.as_of_date,
                features.c.version,
                features.c["values"],
                features.c.missing,
            ).join(
                newest,
                (features.c.instrument_id == newest.c.instrument_id)
                & (features.c.as_of_date == newest.c.as_of_date)
                & (features.c.version == newest.c.version)
                & (features.c.feature_set_version == FEATURE_SET_VERSION),
            )
        )
        return {
            (r.instrument_id, r.as_of_date): (r.version, r.values, tuple(r.missing)) for r in rows
        }

    async def write(
        self,
        rows: Sequence[FeatureRow],
        instrument_ids: Mapping[str, int],
        *,
        input_snapshot_ids: Mapping[str, str],
        knowledge_cutoff: datetime,
    ) -> int:
        """Append new rows and corrected versions. Returns how many were written."""
        if not rows:
            return 0
        latest = await self._latest(
            sorted({instrument_ids[r.symbol] for r in rows}), [r.as_of_date for r in rows]
        )
        records = []
        for r in rows:
            key = (instrument_ids[r.symbol], r.as_of_date)
            previous = latest.get(key)
            if previous and (previous[1], previous[2]) == (r.values, r.missing):
                continue
            records.append(
                {
                    "instrument_id": key[0],
                    "as_of_date": r.as_of_date,
                    "feature_set_version": FEATURE_SET_VERSION,
                    "version": previous[0] + 1 if previous else 1,
                    "values": r.values,
                    "missing": list(r.missing),
                    "pipeline_version": PIPELINE_VERSION,
                    "input_snapshot_id": input_snapshot_ids[r.symbol],
                    "knowledge_cutoff": knowledge_cutoff,
                }
            )
        written = 0
        for start in range(0, len(records), _CHUNK):
            result = await self._session.execute(
                insert(features)
                .values(records[start : start + _CHUNK])
                .on_conflict_do_nothing()  # a concurrent writer stored this version first
                .returning(features.c.as_of_date)
            )
            written += len(result.all())
        return written


def _latest_versions(
    instrument_ids: Sequence[int] | None,
    start: date,
    end: date,
    knowledge_cutoff: datetime | None = None,
) -> Any:
    """Newest version of every row in ``[start, end]`` (a subquery).

    With ``knowledge_cutoff``, only versions computed with what we knew by then.
    """
    ranked = select(
        features,
        func.row_number()
        .over(
            partition_by=(features.c.instrument_id, features.c.as_of_date),
            order_by=features.c.version.desc(),
        )
        .label("rank"),
    ).where(
        features.c.as_of_date.between(start, end),
        features.c.feature_set_version == FEATURE_SET_VERSION,
    )
    if instrument_ids is not None:
        ranked = ranked.where(features.c.instrument_id.in_(instrument_ids))
    if knowledge_cutoff is not None:
        ranked = ranked.where(features.c.knowledge_cutoff <= knowledge_cutoff)
    return ranked.subquery()


class FeatureReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def frame(
        self,
        start: date,
        end: date,
        knowledge_cutoff: datetime,
        *,
        lineage: bool = False,
        symbols: Sequence[str] | None = None,
    ) -> pd.DataFrame:
        """Wide frame (symbol, as_of_date, incomplete, one column per feature).

        Each row is the newest version computed by ``knowledge_cutoff``. With
        ``lineage``, also instrument_id, version and input_snapshot_id.
        ``symbols`` limits the frame to those instruments.
        """
        latest = _latest_versions(None, start, end, knowledge_cutoff)
        extra = (
            [latest.c.instrument_id, latest.c.version, latest.c.input_snapshot_id]
            if lineage
            else []
        )
        stmt = (
            select(
                instruments.c.symbol,
                latest.c.as_of_date,
                latest.c.incomplete,
                latest.c["values"],
                *extra,
            )
            .join(instruments, instruments.c.id == latest.c.instrument_id)
            .where(latest.c.rank == 1)
        )
        if symbols is not None:
            stmt = stmt.where(instruments.c.symbol.in_(symbols))
        rows = await self._session.execute(stmt)
        records = [
            {
                **{k: v for k, v in r._mapping.items() if k != "values"},
                **r.values,
            }
            for r in rows
        ]
        return pd.DataFrame.from_records(records)


class FeatureStore:
    """Maintenance operations on derived.features (a cache: safe to drop)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def delete_range(self, instrument_ids: Sequence[int], start: date, end: date) -> int:
        result = await self._session.execute(
            delete(features)
            .where(
                features.c.instrument_id.in_(instrument_ids),
                features.c.as_of_date.between(start, end),
            )
            .returning(features.c.as_of_date)
        )
        return len(result.all())

    async def digest(self, instrument_ids: Sequence[int], start: date, end: date) -> str:
        """Hash of the current content: newest version per row, lineage excluded.

        Two stores with the same digest serve the same features, whatever
        their version history or computation time.
        """
        latest = _latest_versions(instrument_ids, start, end)
        rows = await self._session.execute(
            select(
                latest.c.instrument_id, latest.c.as_of_date, latest.c["values"], latest.c.missing
            )
            .where(latest.c.rank == 1)
            .order_by(latest.c.instrument_id, latest.c.as_of_date)
        )
        digest = hashlib.sha256()
        for r in rows:
            record = [r.instrument_id, r.as_of_date.isoformat(), r.values, sorted(r.missing)]
            digest.update(json.dumps(record, sort_keys=True).encode())
        return digest.hexdigest()
