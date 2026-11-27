from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.features.build import PIPELINE_VERSION
from copilot.infra.db import create_session_factory
from copilot.infra.tables import features, price_bars
from copilot.pipelines.features import FeatureInputs, build_features, iter_features
from tests.integration.seed import (
    MODEL,
    reset_macro,
    seed_article,
    seed_bars,
    seed_instruments,
    seed_macro,
)

CAL = NyseCalendar()
SEEDED = datetime(2025, 4, 1, tzinfo=UTC)  # when the raw history was "fetched"
K = datetime(2025, 4, 2, tzinfo=UTC)  # knowledge cutoff of the run
BUILD = (date(2025, 3, 24), date(2025, 3, 28))
INPUTS = FeatureInputs(["VIXCLS", "T10Y2Y", "DFF"], MODEL)


async def seed_history(engine: AsyncEngine, symbols: list[str]) -> dict[str, int]:
    await reset_macro(engine)
    ids = await seed_instruments(engine, symbols)
    await seed_bars(engine, ids, date(2024, 1, 2), date(2025, 3, 31), SEEDED)
    close = CAL.session_close(date(2025, 3, 26))
    await seed_article(
        engine, ids[symbols[0]], f"{symbols[0]}-a", close - timedelta(hours=2), SEEDED, 0.5
    )
    days = {date(2025, 3, 1) + timedelta(days=i): 18.0 + i for i in range(30)}
    await seed_macro(engine, "VIXCLS", days, SEEDED)
    return ids


async def test_builds_rows_with_lineage_and_is_idempotent(engine: AsyncEngine) -> None:
    ids = await seed_history(engine, ["FPA", "FPB"])
    sessions = create_session_factory(engine)

    first = await build_features(sessions, CAL, INPUTS, ["FPA", "FPB", "NOPE"], *BUILD, K)
    again = await build_features(sessions, CAL, INPUTS, ["FPA", "FPB"], *BUILD, K)

    assert (first.symbols, first.rows, first.inserted) == (2, 10, 10)
    assert again.inserted == 0
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(features)
                .where(features.c.instrument_id == ids["FPA"])
                .order_by(features.c.as_of_date)
            )
        ).all()
    assert [r.as_of_date for r in rows] == CAL.sessions(*BUILD)
    row = rows[2]  # 2025-03-26: the article day
    assert row.values["sentiment"] == 0.5
    # Vintage 03-26 only counts from the end of 03-26, so the close sees obs 03-24 (vintage 03-25)
    assert row.values["vix"] == 18.0 + 23
    assert (row.pipeline_version, row.knowledge_cutoff) == (PIPELINE_VERSION, K)
    assert len(row.input_snapshot_id) == 16


async def test_facts_learned_after_the_cutoff_change_nothing(engine: AsyncEngine) -> None:
    """End-to-end no-look-ahead: append late facts to every raw table, recompute at K."""
    ids = await seed_history(engine, ["FPC"])
    sessions = create_session_factory(engine)

    async def compute(cutoff: datetime) -> list[object]:
        return [
            item async for item in iter_features(sessions, CAL, INPUTS, ["FPC"], *BUILD, cutoff)
        ]

    before = await compute(K)

    # Learned after K (known_at defaults to now(), which is later than K):
    async with engine.begin() as conn:
        await conn.execute(
            price_bars.insert().values(
                instrument_id=ids["FPC"],
                bar_date=date(2025, 3, 25),
                open=1.0,
                high=1.0,
                low=1.0,
                close=1.0,
                adj_close=1.0,
                volume=1,
                source="tiingo",
            )
        )
    late = datetime.now(UTC)
    close = CAL.session_close(date(2025, 3, 27))
    await seed_article(engine, ids["FPC"], "FPC-late", close - timedelta(hours=1), late, -0.9)
    await seed_macro(engine, "T10Y2Y", {date(2025, 3, 20): -1.0}, late)

    assert await compute(K) == before
    assert await compute(late + timedelta(seconds=1)) != before  # the facts do matter
