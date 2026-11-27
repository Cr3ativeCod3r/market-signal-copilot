from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.infra.db import create_session_factory
from copilot.pipelines.features import FeatureInputs, build_features
from copilot.snapshots.export import EmptySnapshot, export_snapshot
from copilot.snapshots.store import load_snapshot
from tests.integration.seed import MODEL, reset_macro, seed_bars, seed_instruments

CAL = NyseCalendar()
SEEDED = datetime(2025, 4, 1, tzinfo=UTC)
K = datetime(2025, 4, 2, tzinfo=UTC)
RANGE = (date(2025, 3, 3), date(2025, 3, 14))
INPUTS = FeatureInputs(["VIXCLS"], MODEL)


async def test_export_is_deterministic_and_includes_the_benchmark(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    await reset_macro(engine)
    ids = await seed_instruments(engine, ["SNA", "SNB", "SNBENCH"])
    await seed_bars(engine, ids, date(2024, 6, 3), date(2025, 3, 31), SEEDED)
    sessions = create_session_factory(engine)
    await build_features(sessions, CAL, INPUTS, ["SNA", "SNB"], *RANGE, K)

    first = await export_snapshot(sessions, tmp_path, *RANGE, K, benchmark="SNBENCH")
    second = await export_snapshot(sessions, tmp_path / "again", *RANGE, K, benchmark="SNBENCH")

    assert first == second
    snapshot = load_snapshot(tmp_path, first)
    ours = snapshot.features[snapshot.features["symbol"].isin(["SNA", "SNB"])]
    assert len(ours) == 2 * len(CAL.sessions(*RANGE))
    assert {"rsi_14", "mom_12_1", "sentiment", "vix"} <= set(snapshot.features.columns)
    bench = snapshot.prices[snapshot.prices["symbol"] == "SNBENCH"]
    assert bench["bar_date"].max() == date(2025, 3, 31)  # prices run past the range for labels
    assert snapshot.manifest["knowledge_cutoff"] == K.isoformat()

    only_a = await export_snapshot(
        sessions, tmp_path, *RANGE, K, benchmark="SNBENCH", symbols=["SNA"]
    )
    assert set(load_snapshot(tmp_path, only_a).features["symbol"]) == {"SNA"}
    assert snapshot.features["in_universe"].all()  # no membership dates: always a member


async def test_membership_is_point_in_time(engine: AsyncEngine, tmp_path: Path) -> None:
    from copilot.domain.instruments import Instrument
    from copilot.repositories.instruments import InstrumentRepository

    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        await InstrumentRepository(s).upsert(
            [Instrument(symbol="SNJOIN", name="x", sp500_added=date(2025, 3, 10))]
        )
        ids = await InstrumentRepository(s).ids_by_symbol()
    await seed_bars(engine, {"SNJOIN": ids["SNJOIN"]}, date(2024, 6, 3), date(2025, 3, 31), SEEDED)
    await build_features(sessions, CAL, INPUTS, ["SNJOIN"], *RANGE, K)

    snapshot_id = await export_snapshot(
        sessions, tmp_path, *RANGE, K, benchmark="SNJOIN", symbols=["SNJOIN"]
    )
    frame = load_snapshot(tmp_path, snapshot_id).features
    joined = frame.set_index("as_of_date")["in_universe"]
    assert not joined[date(2025, 3, 7)]
    assert joined[date(2025, 3, 10)]


async def test_features_computed_after_the_cutoff_are_excluded(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    ids = await seed_instruments(engine, ["SNLATE"])
    await seed_bars(engine, ids, date(2024, 6, 3), date(2025, 3, 31), SEEDED)
    sessions = create_session_factory(engine)
    window = (date(2023, 3, 1), date(2023, 3, 10))  # no other test builds features here
    await build_features(sessions, CAL, INPUTS, ["SNLATE"], date(2025, 3, 3), date(2025, 3, 7), K)

    with pytest.raises(EmptySnapshot):
        await export_snapshot(sessions, tmp_path, *window, K, benchmark="SPY")
    with pytest.raises(EmptySnapshot):
        await export_snapshot(
            sessions, tmp_path, date(2025, 3, 3), date(2025, 3, 7), SEEDED, benchmark="SPY"
        )
