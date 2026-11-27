"""Append-only, idempotent writer for macro vintages (DDIA ch. 8, 12).

The natural key is (series, observation date, vintage date). Refetching
the full vintage history inserts nothing new; a revision published by
the source arrives as a new vintage and becomes a new row. Only the raw
records behind newly inserted rows are kept as payload, so a daily
refetch of a long series doesn't store megabytes of duplicates.
"""

from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import macro_observations, provider_payloads, quarantine
from copilot.ports.macro import MacroFetchResult, MacroObservation

_CHUNK = 5_000


@dataclass(frozen=True, slots=True)
class MacroWriteReport:
    inserted: int = 0
    unchanged: int = 0
    quarantined: int = 0


def _key(o: MacroObservation) -> tuple[str, object, object]:
    return o.series_id, o.observation_date, o.vintage_date


class MacroWriter:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def write(self, result: MacroFetchResult) -> MacroWriteReport:
        """Append new vintages. Impossible ones go to raw.quarantine instead (DDIA ch. 13).

        A value can't be published before the period it describes. ALFRED
        has a few such records (VIX on some holidays); using them would leak
        a value into sessions before it existed, so they are set aside with a
        reason rather than dropped silently or allowed to fail the import.
        """
        impossible = [
            (o, raw)
            for o, raw in zip(result.observations, result.payload, strict=True)
            if o.vintage_date < o.observation_date
        ]
        if impossible:
            await self._quarantine(result, impossible)
            bad = {id(o) for o, _ in impossible}
            kept = [
                (o, raw)
                for o, raw in zip(result.observations, result.payload, strict=True)
                if id(o) not in bad
            ]
            result = replace(
                result, observations=[o for o, _ in kept], payload=[raw for _, raw in kept]
            )
        report = await self._append(result)
        return replace(report, quarantined=len(impossible))

    async def _quarantine(
        self, result: MacroFetchResult, rows: list[tuple[MacroObservation, Any]]
    ) -> None:
        seen = {
            tuple(r)
            for r in await self._session.execute(
                select(
                    quarantine.c.record["date"].astext, quarantine.c.record["realtime_start"].astext
                )
                .where(quarantine.c.kind == "macro_observation")
                .where(quarantine.c.reason.like(f"{rows[0][0].series_id}:%"))
            )
        }
        fresh = [(o, raw) for o, raw in rows if (raw["date"], raw["realtime_start"]) not in seen]
        if not fresh:
            return  # already set aside by an earlier run
        await self._session.execute(
            quarantine.insert(),
            [
                {
                    "source": result.source,
                    "kind": "macro_observation",
                    "record": raw,
                    "reason": (
                        f"{o.series_id}: vintage {o.vintage_date} precedes "
                        f"observation {o.observation_date}"
                    ),
                }
                for o, raw in fresh
            ],
        )

    async def _append(self, result: MacroFetchResult) -> MacroWriteReport:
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
