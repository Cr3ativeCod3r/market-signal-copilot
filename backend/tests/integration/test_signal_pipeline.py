from datetime import UTC, date, datetime

import pytest
from redis.asyncio import Redis
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.domain.instruments import Instrument
from copilot.infra.clock import FixedClock
from copilot.infra.db import create_session_factory
from copilot.infra.tables import features, signals
from copilot.jobs.fencing import LeaseManager
from copilot.jobs.runner import RunOutcome
from copilot.pipelines.features import FeatureInputs, build_features
from copilot.pipelines.signals import SignalConfig, generate_signals
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.outbox import Outbox
from copilot.services.derived import DailyDerived
from tests.integration.seed import MODEL, reset_macro, seed_bars, seed_instruments

CAL = NyseCalendar()
SEEDED = datetime(2025, 4, 1, tzinfo=UTC)
K = datetime(2025, 4, 2, tzinfo=UTC)
DAY = date(2025, 3, 28)
SYMBOLS = ["SGA", "SGB", "SGC", "SGD", "SGE", "SGF"]
CONFIG = SignalConfig(benchmark="SGBENCH", min_train_sessions=250)


async def test_daily_signals_with_lineage(engine: AsyncEngine) -> None:
    await reset_macro(engine)
    ids = await seed_instruments(engine, [*SYMBOLS, "SGBENCH"])
    await seed_bars(engine, ids, date(2022, 1, 3), date(2025, 3, 31), SEEDED)
    sessions = create_session_factory(engine)
    inputs = FeatureInputs(["VIXCLS"], MODEL)
    await build_features(sessions, CAL, inputs, SYMBOLS, date(2023, 6, 1), DAY, K)

    report = await generate_signals(sessions, DAY, K, CONFIG)
    rerun = await generate_signals(sessions, DAY, K, CONFIG)

    assert report.baseline >= len(SYMBOLS)
    assert report.model >= len(SYMBOLS)
    assert rerun.written == 0  # same features, nothing to refresh
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(signals, features.c.input_snapshot_id.label("feature_input"))
                .join(
                    features,
                    (features.c.instrument_id == signals.c.instrument_id)
                    & (features.c.as_of_date == signals.c.as_of_date)
                    & (features.c.version == signals.c.feature_version),
                )
                .where(signals.c.instrument_id.in_([ids[s] for s in SYMBOLS]))
            )
        ).all()
    assert {r.model_version for r in rows} == {"baseline@1", "lgbm@1"}
    assert len(rows) == 2 * len(SYMBOLS)
    for row in rows:
        assert row.input_snapshot_id == row.feature_input  # traceable to its feature row
        assert (row.pipeline_version, row.knowledge_cutoff) == ("signals@2", K)
        if row.model_version == "lgbm@1":
            assert 0 <= row.prob <= 1
        else:
            assert row.prob is None
        # No signal without risk.
        assert 0 <= row.weight <= CONFIG.risk.max_weight
        assert row.weight == 0 or row.direction == "long"
        assert row.vol_source == "model"  # enough history to fit the volatility model
        assert row.vol_forecast > 0
        assert row.var_confidence == CONFIG.risk.var_confidence
        assert row.cvar >= row.var
        assert row.stop_price > 0
        assert 0 < row.stop_distance < 1
        assert row.drawdown_at_stop == pytest.approx(row.weight * row.stop_distance)
    for model_version in ("baseline@1", "lgbm@1"):
        book = [r.weight for r in rows if r.model_version == model_version]
        # All seeded stocks share one sector, so the sector cap binds the book.
        assert sum(book) <= CONFIG.risk.max_sector + 1e-12


async def test_schema_rejects_a_signal_without_risk(engine: AsyncEngine) -> None:
    ids = await seed_instruments(engine, ["SGNORISK"])
    row = {
        "instrument_id": ids["SGNORISK"],
        "as_of_date": DAY,
        "model_version": "baseline@1",
        "direction": "long",
        "score": 1.0,
        "incomplete": False,
        "feature_version": 1,
        "input_snapshot_id": "x",
        "pipeline_version": "signals@2",
        "knowledge_cutoff": K,
    }
    for bad in ({}, {"weight": float("nan"), "var_confidence": 0.95}):
        with pytest.raises(IntegrityError, match="check constraint"):
            async with engine.begin() as conn:
                await conn.execute(insert(signals).values(**row, **bad))


async def test_too_little_history_falls_back_to_the_baseline(engine: AsyncEngine) -> None:
    ids = await seed_instruments(engine, ["SGX", "SGY", "SGBENCH2"])
    await seed_bars(engine, ids, date(2024, 1, 2), date(2025, 3, 31), SEEDED)
    sessions = create_session_factory(engine)
    await build_features(
        sessions, CAL, FeatureInputs(["VIXCLS"], MODEL), ["SGX", "SGY"], DAY, DAY, K
    )

    report = await generate_signals(
        sessions, DAY, K, SignalConfig(benchmark="SGBENCH2", min_train_sessions=10_000)
    )

    assert report.model == 0
    assert report.baseline >= 2


async def test_daily_job_runs_once_per_session(engine: AsyncEngine, redis: Redis) -> None:
    sessions = create_session_factory(engine)
    job = DailyDerived(
        sessions,
        LeaseManager(redis, sessions),
        CAL,
        FixedClock(datetime(2025, 3, 28, 23, tzinfo=UTC)),
        FeatureInputs(["VIXCLS"], MODEL),
        CONFIG,
    )

    async with sessions() as s:
        before = await Outbox(s).last_id()

    first = await job.run(SYMBOLS)
    second = await job.run(SYMBOLS)

    assert (first, second) == (RunOutcome.SUCCEEDED, RunOutcome.SKIPPED)
    async with sessions() as s:
        events = await Outbox(s).after(before, 10)
    assert [(e.event_type, e.payload) for e in events] == [
        ("signals_updated", {"as_of_date": "2025-03-28"})
    ]  # one per published session, written with the refreshed view


async def test_only_index_members_of_the_day_get_signals(engine: AsyncEngine) -> None:
    """A stock removed from the index before the session gets no signal."""
    ids = await seed_instruments(engine, ["SGIN", "SGOUT", "SGBENCH3"])
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        await InstrumentRepository(s).upsert(
            [Instrument(symbol="SGOUT", name="SGOUT", sp500_removed=date(2025, 1, 2))]
        )
    await seed_bars(engine, ids, date(2024, 1, 2), date(2025, 3, 31), SEEDED)
    await build_features(
        sessions, CAL, FeatureInputs(["VIXCLS"], MODEL), ["SGIN", "SGOUT"], DAY, DAY, K
    )

    await generate_signals(
        sessions, DAY, K, SignalConfig(benchmark="SGBENCH3", min_train_sessions=10_000)
    )

    async with engine.connect() as conn:
        scored = set(
            (
                await conn.execute(
                    select(signals.c.instrument_id).where(
                        signals.c.instrument_id.in_([ids["SGIN"], ids["SGOUT"]])
                    )
                )
            ).scalars()
        )
    assert scored == {ids["SGIN"]}
