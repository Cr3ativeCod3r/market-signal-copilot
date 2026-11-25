"""Leakage control (DDIA ch. 12): the harness must be able to tell a leak from a signal.

On pure noise the real pipeline finds nothing. Then a future value is
smuggled into a feature column, the way a careless join or a missing
shift would do it. If the backtest didn't flag that as "too good to be
true", a passing backtest would prove nothing about the real pipeline.
"""

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from copilot.backtest.run import BacktestConfig, run_backtest
from copilot.domain.labels import forward_returns, wide_closes
from copilot.snapshots.store import Snapshot, load_snapshot, write_snapshot
from tests.synthetic import BENCHMARK, synthetic_frames

CONFIG = BacktestConfig(min_train_sessions=300, test_size=100, top_n=5)


def snapshot_with(root: Path, features: pd.DataFrame, prices: pd.DataFrame) -> Snapshot:
    manifest = {"feature_set_version": "v1", "benchmark": BENCHMARK}
    return load_snapshot(root, write_snapshot(root, features, prices, manifest))


def leak(features: pd.DataFrame, prices: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Put the forward return over ``horizon`` into ``ret_5d``: a look-ahead bug."""
    future = forward_returns(wide_closes(prices), horizon).stack().rename("future")
    future.index.names = ["as_of_date", "symbol"]
    leaked = features.merge(future.reset_index(), on=["symbol", "as_of_date"], how="left")
    return leaked.assign(ret_5d=leaked["future"]).drop(columns="future")


@pytest.mark.parametrize("horizon", [1, 5])
def test_injected_leak_inflates_results_and_the_real_pipeline_does_not(
    tmp_path: Path, horizon: int
) -> None:
    features, prices = synthetic_frames(strength=0.0, seed=21)  # no real signal at all
    config = replace(CONFIG, horizon=horizon, rebalance_every=horizon)

    honest = run_backtest(snapshot_with(tmp_path / "honest", features, prices), config).metrics()
    leaky = run_backtest(
        snapshot_with(tmp_path / "leaky", leak(features, prices, horizon), prices), config
    ).metrics()

    # On noise the honest strategy shows no skill: it trails SPY by its trading costs.
    assert honest["information_ratio"] < 0.5
    assert honest["strategy"]["total_return"] < honest["strategy_gross"]["total_return"]
    # The leak looks spectacular, which is exactly what should raise suspicion.
    assert leaky["information_ratio"] > 5.0
    assert leaky["strategy"]["sharpe"] > honest["strategy"]["sharpe"] + 2
