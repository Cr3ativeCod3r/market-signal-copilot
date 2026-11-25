"""Straggler events: a late source produces a corrected version, never an overwrite."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.infra.db import create_session_factory
from copilot.infra.tables import features, price_bars
from copilot.pipelines.features import FeatureInputs, build_features
from tests.integration.seed import (
    MODEL,
    reset_macro,
    seed_article,
    seed_bars,
    seed_instruments,
    seed_macro,
)

CAL = NyseCalendar()
DAY = date(2025, 3, 28)
CLOSE = CAL.session_close(DAY)
INPUTS = FeatureInputs(["VIXCLS", "T10Y2Y", "DFF"], MODEL)


async def test_late_data_appends_a_corrected_version(engine: AsyncEngine) -> None:
    await reset_macro(engine)
    ids = await seed_instruments(engine, ["STRG"])
    sessions = create_session_factory(engine)
    early = CLOSE + timedelta(hours=1)  # first run, right after the close
    await seed_bars(engine, ids, date(2024, 1, 2), DAY - timedelta(days=1), early)
    for series in INPUTS.macro_series:
        days = {DAY - timedelta(days=i): 2.0 for i in range(1, 60)}
        await seed_macro(engine, series, days, early)
    fetched = CLOSE - timedelta(hours=2)  # the last news fetch ran before the close
    await seed_article(engine, ids["STRG"], "strg-old", CLOSE - timedelta(days=1), fetched, 0.1)

    first = await build_features(sessions, CAL, INPUTS, ["STRG"], DAY, DAY, early)

    # Overnight the bar for DAY and a story published before the close arrive.
    async with engine.begin() as conn:
        await conn.execute(
            price_bars.insert().values(
                instrument_id=ids["STRG"],
                bar_date=DAY,
                open=500.0,
                high=500.0,
                low=500.0,
                close=500.0,
                adj_close=500.0,
                volume=1,
                source="tiingo",
            )
        )
    fetched_late = datetime.now(UTC) - timedelta(minutes=1)
    await seed_article(
        engine, ids["STRG"], "strg-late", CLOSE - timedelta(hours=1), fetched_late, -0.8
    )
    late = datetime.now(UTC) + timedelta(seconds=5)  # after the DB stamped the late bar

    second = await build_features(sessions, CAL, INPUTS, ["STRG"], DAY, DAY, late)
    third = await build_features(sessions, CAL, INPUTS, ["STRG"], DAY, DAY, late)

    assert (first.inserted, second.inserted, third.inserted) == (1, 1, 0)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(features)
                .where(features.c.instrument_id == ids["STRG"], features.c.as_of_date == DAY)
                .order_by(features.c.version)
            )
        ).all()
    v1, v2 = rows
    assert (v1.version, v1.incomplete, v1.missing) == (1, True, ["news", "prices"])
    assert (v2.version, v2.incomplete, v2.missing) == (2, False, [])
    assert v1.knowledge_cutoff == early  # the first version is kept exactly as computed
    assert v2.knowledge_cutoff == late
    assert v2.values["sentiment"] < 0 < v1.values["sentiment"]
    assert v2.values["ret_1d"] != v1.values["ret_1d"]
    assert v1.input_snapshot_id != v2.input_snapshot_id
