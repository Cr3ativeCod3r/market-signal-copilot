import json
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.adapters.fred import parse_observations
from copilot.infra.db import create_session_factory
from copilot.infra.tables import macro_observations, provider_payloads
from copilot.ingestion.macro import MacroWriter
from copilot.ports.macro import MacroFetchResult

RECORDS = json.loads(
    (Path(__file__).parents[1] / "fixtures/fred/t10y2y_vintages.json").read_text()
)["observations"]


def _result(series: str, records: list[dict[str, str]]) -> MacroFetchResult:
    return MacroFetchResult("fred", "/obs", 1, parse_observations(series, records), records)


async def _rows(engine: AsyncEngine, series: str) -> list[tuple[date, date, float | None]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            select(
                macro_observations.c.observation_date,
                macro_observations.c.vintage_date,
                macro_observations.c.value,
            )
            .where(macro_observations.c.series_id == series)
            .order_by("observation_date", "vintage_date")
        )
        return [tuple(r) for r in rows]  # type: ignore[misc]


async def test_refetch_is_idempotent_and_revision_is_a_new_vintage(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    first_fetch = RECORDS[:1] + RECORDS[2:]  # before the 2025-01-08 revision

    async with sessions() as s, s.begin():
        first = await MacroWriter(s).write(_result("MW1", first_fetch))
    async with sessions() as s, s.begin():
        again = await MacroWriter(s).write(_result("MW1", first_fetch))
    async with sessions() as s, s.begin():
        revised = await MacroWriter(s).write(_result("MW1", RECORDS))

    assert (first.inserted, again.inserted, revised.inserted) == (3, 0, 1)
    assert await _rows(engine, "MW1") == [
        (date(2025, 1, 2), date(2025, 1, 3), 0.31),
        (date(2025, 1, 2), date(2025, 1, 8), 0.33),  # old vintage kept, revision appended
        (date(2025, 1, 3), date(2025, 1, 6), 0.35),
        (date(2025, 1, 6), date(2025, 1, 7), None),
    ]


async def test_payload_keeps_only_records_behind_new_rows(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        await MacroWriter(s).write(_result("MW2", RECORDS[:2]))
    async with sessions() as s, s.begin():
        await MacroWriter(s).write(_result("MW2", RECORDS))

    async with engine.connect() as conn:
        payload = (
            await conn.execute(
                select(provider_payloads.c.payload)
                .join(macro_observations, macro_observations.c.payload_id == provider_payloads.c.id)
                .where(
                    macro_observations.c.series_id == "MW2",
                    macro_observations.c.observation_date == date(2025, 1, 6),
                )
            )
        ).scalar_one()
    assert payload == RECORDS[2:]


async def test_impossible_vintage_is_quarantined_once(engine: AsyncEngine) -> None:
    from copilot.infra.tables import quarantine

    records = [
        {
            "date": "2018-10-05",
            "realtime_start": "2018-10-08",
            "realtime_end": "9999-12-31",
            "value": "14.8",
        },
        {
            "date": "2018-10-08",
            "realtime_start": "2018-10-05",
            "realtime_end": "9999-12-31",
            "value": "15.7",
        },
    ]
    sessions = create_session_factory(engine)

    async with sessions() as s, s.begin():
        first = await MacroWriter(s).write(_result("MW3", records))
    async with sessions() as s, s.begin():
        again = await MacroWriter(s).write(_result("MW3", records))

    assert (first.inserted, first.quarantined) == (1, 1)
    assert again.inserted == 0
    async with engine.connect() as conn:
        reasons = (
            (
                await conn.execute(
                    select(quarantine.c.reason).where(quarantine.c.reason.like("MW3:%"))
                )
            )
            .scalars()
            .all()
        )
    assert reasons == ["MW3: vintage 2018-10-05 precedes observation 2018-10-08"]
    assert await _rows(engine, "MW3") == [(date(2018, 10, 5), date(2018, 10, 8), 14.8)]
