"""A backtest report always sits next to a buy-and-hold benchmark.

Absolute returns say little: a long-only stock strategy made money in
most years of the last decade simply because the market did. The
question is whether it beat holding SPY after costs. The report can't be
built without the benchmark, so the comparison can't be left out.
"""

import math
from dataclasses import dataclass

import pandas as pd

from copilot.backtest.costs import CostModel, net_returns
from copilot.backtest.engine import BacktestPath, daily_returns, simulate
from copilot.backtest.metrics import TRADING_DAYS, Metrics, compute_metrics


class MissingBenchmark(Exception):
    """The benchmark has no prices for the backtest period."""


@dataclass(frozen=True, slots=True)
class BacktestReport:
    benchmark_symbol: str
    strategy: Metrics
    """After costs."""
    strategy_gross: Metrics
    benchmark: Metrics
    """Buy and hold, after paying to buy it once."""
    excess_cagr: float
    information_ratio: float
    net_returns: pd.Series
    benchmark_returns: pd.Series

    def summary(self) -> dict[str, object]:
        return {
            "benchmark_symbol": self.benchmark_symbol,
            "strategy": self.strategy.as_dict(),
            "strategy_gross": self.strategy_gross.as_dict(),
            "benchmark": self.benchmark.as_dict(),
            "excess_cagr": round(self.excess_cagr, 6),
            "information_ratio": round(self.information_ratio, 6),
        }


def benchmark_path(closes: pd.DataFrame, symbol: str) -> BacktestPath:
    """Fully invested in ``symbol`` from the first session on."""
    if symbol not in closes or closes[symbol].dropna().empty:
        raise MissingBenchmark(f"no prices for benchmark {symbol}")
    weights = pd.DataFrame({symbol: 1.0}, index=closes.index)
    return simulate(weights, daily_returns(closes[[symbol]]))


def build_report(
    path: BacktestPath, closes: pd.DataFrame, benchmark: str, costs: CostModel
) -> BacktestReport:
    """Compare a strategy path with buy-and-hold ``benchmark`` over the same sessions."""
    bench_path = benchmark_path(closes.loc[path.gross.index], benchmark)
    strategy_net = net_returns(path.gross, path.turnover, costs)
    bench_net = net_returns(bench_path.gross, bench_path.turnover, costs)
    excess = strategy_net - bench_net
    excess_std = float(excess.std(ddof=1)) if len(excess) > 1 else 0.0
    strategy = compute_metrics(strategy_net, path.turnover)
    bench = compute_metrics(bench_net, bench_path.turnover)
    return BacktestReport(
        benchmark_symbol=benchmark,
        strategy=strategy,
        strategy_gross=compute_metrics(path.gross, path.turnover),
        benchmark=bench,
        excess_cagr=strategy.cagr - bench.cagr,
        information_ratio=(
            float(excess.mean()) / excess_std * math.sqrt(TRADING_DAYS)
            if excess_std > 1e-12
            else 0.0
        ),
        net_returns=strategy_net,
        benchmark_returns=bench_net,
    )
