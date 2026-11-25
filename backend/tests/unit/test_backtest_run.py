import json
from dataclasses import replace
from pathlib import Path

import pytest

from copilot.backtest.run import CODE_VERSION, BacktestConfig, cache_key, run_backtest
from tests.synthetic import synthetic_snapshot

FAST = BacktestConfig(min_train_sessions=300, test_size=100, top_n=5)


def test_two_runs_are_bit_identical(tmp_path: Path) -> None:
    snapshot = synthetic_snapshot(tmp_path)

    first = run_backtest(snapshot, FAST, seed=1)
    second = run_backtest(snapshot, FAST, seed=1)

    assert json.dumps(first.metrics(), sort_keys=True) == json.dumps(
        second.metrics(), sort_keys=True
    )
    assert first.predictions.equals(second.predictions)


def test_finds_a_planted_signal_out_of_sample(tmp_path: Path) -> None:
    # The planted signal predicts the next session only, so trade on that horizon.
    daily = replace(FAST, horizon=1, rebalance_every=1)
    result = run_backtest(synthetic_snapshot(tmp_path), daily, seed=1)
    metrics = result.metrics()

    assert result.folds == 4
    assert metrics["strategy"]["sharpe"] > 1
    assert metrics["excess_cagr"] > 0
    assert metrics["calibration"]["ece"] < 0.1
    assert metrics["benchmark_symbol"] == "SPY"


def test_baseline_strategy_runs_without_training(tmp_path: Path) -> None:
    config = replace(FAST, strategy="baseline")
    metrics = run_backtest(synthetic_snapshot(tmp_path), config).metrics()
    assert "calibration" not in metrics
    assert metrics["strategy"]["sessions"] > 0


def test_too_short_history_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="training sessions"):
        run_backtest(synthetic_snapshot(tmp_path, n_days=200), FAST)


def test_cache_key_covers_every_input() -> None:
    base = cache_key("snap", FAST, CODE_VERSION, 0)
    same = BacktestConfig(min_train_sessions=300, test_size=100, top_n=5)
    assert base == cache_key("snap", same, CODE_VERSION, 0)
    variants = {
        cache_key("other", FAST, CODE_VERSION, 0),
        cache_key("snap", replace(FAST, top_n=6), CODE_VERSION, 0),
        cache_key("snap", FAST, "backtest@2", 0),
        cache_key("snap", FAST, CODE_VERSION, 1),
    }
    assert base not in variants
    assert len(variants) == 4
