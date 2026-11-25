import pandas as pd
import pytest

from copilot.backtest.costs import CostModel
from copilot.backtest.engine import daily_returns, simulate
from copilot.backtest.report import MissingBenchmark, build_report

INDEX = pd.Index(["d0", "d1", "d2", "d3"])
CLOSES = pd.DataFrame(
    {"A": [100.0, 110.0, 121.0, 121.0], "SPY": [400.0, 404.0, 408.04, 404.0]}, index=INDEX
)
FREE = CostModel(half_spread_bps=0, slippage_bps=0)


def strategy_path():  # type: ignore[no-untyped-def]
    return simulate(pd.DataFrame({"A": 1.0}, index=INDEX), daily_returns(CLOSES[["A"]]))


def test_report_always_carries_the_benchmark() -> None:
    report = build_report(strategy_path(), CLOSES, "SPY", FREE)

    spy = CLOSES["SPY"]
    assert report.benchmark.total_return == pytest.approx(spy.iloc[-1] / spy.iloc[0] - 1)
    assert report.strategy.total_return == pytest.approx(0.21)
    assert report.excess_cagr == pytest.approx(report.strategy.cagr - report.benchmark.cagr)
    assert set(report.summary()) >= {"strategy", "benchmark", "benchmark_symbol"}


def test_costs_hit_both_sides_and_show_against_gross() -> None:
    report = build_report(strategy_path(), CLOSES, "SPY", CostModel(slippage_bps=50))
    assert report.strategy.total_return < report.strategy_gross.total_return
    assert report.benchmark.total_return < CLOSES["SPY"].iloc[-1] / 400.0 - 1  # paid to buy


def test_no_benchmark_no_report() -> None:
    with pytest.raises(MissingBenchmark):
        build_report(strategy_path(), CLOSES[["A"]], "SPY", FREE)
    with pytest.raises(MissingBenchmark):
        build_report(strategy_path(), CLOSES.assign(SPY=float("nan")), "SPY", FREE)
