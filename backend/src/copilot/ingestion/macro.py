"""Append-only, idempotent writer for macro vintages (DDIA ch. 8, 12).

The natural key is (series, observation date, vintage date). Refetching
the full vintage history inserts nothing new; a revision published by
the source arrives as a new vintage and becomes a new row. Only the raw
records behind newly inserted rows are kept as payload, so a daily
refetch of a long series doesn't store megabytes of duplicates.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import macro_observations, provider_payloads
from copilot.ports.macro import MacroFetchResult, MacroObservation

_CHUNK = 5_000


@dataclass(frozen=True, slots=True)
class MacroWriteReport:
    inserted: int = 0
    unchanged: int = 0


def _key(o: MacroObservation) -> tuple[str, object, object]:
    return o.series_id, o.observation_date, o.vintage_date


class MacroWriter:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def write(self, result: MacroFetchResult) -> MacroWriteReport:
        if not result.observations:
            return MacroWriteReport()
        series = {o.series_id for o in result.observations}
        existing = {
            tuple(r)
            for r in await self._session.execute(
                select(
                    macro_observations.c.series_id,
                    macro_observations.c.observation_date,
                    macro_observations.c.vintage_date,
                ).where(macro_observations.c.series_id.in_(series))
            )
        }
        fresh = [
            (o, raw)
            for o, raw in zip(result.observations, result.payload, strict=True)
            if _key(o) not in existing
        ]
        if not fresh:
            return MacroWriteReport(unchanged=len(result.observations))

        payload_id = (
            await self._session.execute(
                provider_payloads.insert()
                .values(
                    source=result.source,
                    endpoint=result.endpoint,
                    request_params=result.request_params,
                    payload=[raw for _, raw in fresh],
                    parser_version=result.parser_version,
                )
                .returning(provider_payloads.c.id)
            )
        ).scalar_one()
        rows = [
            {
                "series_id": o.series_id,
                "observation_date": o.observation_date,
                "vintage_date": o.vintage_date,
                "value": o.value,
                "source": result.source,
                "payload_id": payload_id,
            }
            for o, _ in fresh
        ]
        count = 0
        for start in range(0, len(rows), _CHUNK):  # stay under the bind-parameter limit
            inserted = await self._session.execute(
                insert(macro_observations)
                .values(rows[start : start + _CHUNK])
                .on_conflict_do_nothing()  # a concurrent writer got there first
                .returning(macro_observations.c.series_id)
            )
            count += len(inserted.all())
        return MacroWriteReport(inserted=count, unchanged=len(result.observations) - count)
