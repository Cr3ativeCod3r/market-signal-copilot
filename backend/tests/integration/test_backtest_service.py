from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.backtest import run as run_module
from copilot.backtest.run import BacktestConfig
from copilot.infra.db import create_session_factory
from copilot.infra.tables import backtest_runs
from copilot.services import backtests
from copilot.services.backtests import run_or_get
from tests.synthetic import synthetic_snapshot

CONFIG = BacktestConfig(min_train_sessions=300, test_size=100, top_n=5)


async def test_same_inputs_run_once_then_come_from_the_store(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    sessions = create_session_factory(engine)
    calls = 0
    real = run_module.run_backtest

    def counting(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(backtests, "run_backtest", counting)

    first = await run_or_get(sessions, tmp_path, snapshot.snapshot_id, CONFIG, seed=3)
    second = await run_or_get(sessions, tmp_path, snapshot.snapshot_id, CONFIG, seed=3)
    other_seed = await run_or_get(sessions, tmp_path, snapshot.snapshot_id, CONFIG, seed=4)

    assert (first.cached, second.cached, other_seed.cached) == (False, True, False)
    assert calls == 2
    assert second.run == first.run
    assert other_seed.run.id != first.run.id
    assert first.run.metrics["strategy"]["sessions"] > 0
    async with engine.connect() as conn:
        stored = (
            await conn.execute(
                select(func.count()).where(
                    backtest_runs.c.snapshot_id == snapshot.snapshot_id,
                    backtest_runs.c.seed.in_([3, 4]),  # other tests share this snapshot id
                )
            )
        ).scalar_one()
    assert stored == 2
