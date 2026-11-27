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
        cache_key("snap", FAST, CODE_VERSION + "-next", 0),
        cache_key("snap", FAST, CODE_VERSION, 1),
    }
    assert base not in variants
    assert len(variants) == 4


def test_rank_ic_measures_the_signal(tmp_path: Path) -> None:
    daily = replace(FAST, horizon=1, rebalance_every=1)
    signal = run_backtest(synthetic_snapshot(tmp_path / "a"), daily, seed=1).metrics()
    noise = run_backtest(synthetic_snapshot(tmp_path / "b", strength=0.0), daily, seed=1).metrics()

    assert signal["rank_ic"]["t"] > 5
    assert abs(noise["rank_ic"]["t"]) < 3


def test_unfilled_slots_can_hold_the_benchmark(tmp_path: Path) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    picky = replace(FAST, strategy="baseline", top_n=14)  # few stocks qualify each day

    cash = run_backtest(snapshot, picky).report
    spy = run_backtest(snapshot, replace(picky, fill="benchmark")).report

    correlation_cash = cash.net_returns.corr(cash.benchmark_returns)
    correlation_spy = spy.net_returns.corr(spy.benchmark_returns)
    assert correlation_spy > correlation_cash


def test_evaluation_window_limits_the_report(tmp_path: Path) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    full = run_backtest(snapshot, FAST)
    late = run_backtest(snapshot, replace(FAST, evaluate_from="2022-01-01"))

    assert str(late.report.net_returns.index[0]) >= "2022-01-01"
    assert late.report.net_returns.equals(
        full.report.net_returns[[str(d) >= "2022-01-01" for d in full.report.net_returns.index]]
    )
    assert late.predictions["as_of_date"].min() >= late.report.net_returns.index[0]
    with pytest.raises(ValueError, match="evaluation window"):
        run_backtest(snapshot, replace(FAST, evaluate_from="2030-01-01"))


def test_only_index_members_of_the_day_are_picked(tmp_path: Path) -> None:
    from copilot.snapshots.store import load_snapshot, write_snapshot
    from tests.synthetic import BENCHMARK, synthetic_frames

    features, prices = synthetic_frames()
    features["in_universe"] = features["symbol"] != "S00"  # S00 joins the index only later
    manifest = {"feature_set_version": "v1", "benchmark": BENCHMARK}
    snapshot = load_snapshot(tmp_path, write_snapshot(tmp_path, features, prices, manifest))

    result = run_backtest(snapshot, FAST)

    assert "S00" not in set(result.predictions["symbol"])


def test_rank_ic_t_does_not_count_overlapping_labels_twice() -> None:
    import numpy as np
    import pandas as pd

    from copilot.backtest.run import rank_ic

    rng = np.random.default_rng(0)
    rows = []
    for block in range(40):  # every 5 sessions share one draw: overlapping 5-day labels
        edge = rng.normal(0.1, 1.0)
        for day in range(5):
            for _stock in range(10):
                score = rng.normal()
                rows.append(
                    {
                        "as_of_date": block * 5 + day,
                        "score": score,
                        "fwd_excess": edge * score + rng.normal(0, 0.1),
                    }
                )
    frame = pd.DataFrame(rows)

    naive = rank_ic(frame, step=1)
    honest = rank_ic(frame, step=5)

    assert honest["sessions"] == 40
    assert abs(naive["t"]) > 1.8 * abs(honest["t"])  # about sqrt(5) apart
