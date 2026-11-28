"""A backtest is a pure function of (snapshot, config, code version, seed). DDIA ch. 11.

Inputs are immutable: a Parquet snapshot addressed by its content hash.
Nothing here reads the database, the network or the clock. Running the
same key twice therefore gives bit-identical results, so a result can be
cached by ``cache_key`` and reproduced at will. When the code changes,
``CODE_VERSION`` changes, and old results stay available next to new
ones instead of being overwritten.

Procedure (walk-forward, out of sample only):
1. Label every (symbol, session) with its forward excess return over the benchmark.
2. Split sessions into expanding-window folds with an embargo of ``horizon``.
3. Per fold: fit the model (and its calibration) on the train window,
   score the test window. The baseline needs no fitting.
4. Every ``rebalance_every`` sessions, hold the ``top_n`` best-scored stocks
   with equal weights; hold cash for empty slots.
5. Simulate, charge costs, compare with buy-and-hold of the benchmark.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

from copilot.backtest.costs import CostModel
from copilot.backtest.engine import BacktestPath, daily_returns, simulate
from copilot.backtest.report import BacktestReport, build_report
from copilot.domain.labels import labels, wide_closes
from copilot.ml.calibration import fit_calibrated, reliability
from copilot.ml.model import ModelConfig
from copilot.ml.walk_forward import walk_forward
from copilot.signals.baseline import LONG, baseline_signals
from copilot.snapshots.store import Snapshot

CODE_VERSION = "backtest@3"


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    strategy: Literal["lgbm", "baseline"] = "lgbm"
    horizon: int = 5
    rebalance_every: int = 5
    top_n: int = 10
    min_train_sessions: int = 504
    """About two years before the first out-of-sample session."""
    test_size: int = 63
    """Refit about once a quarter."""
    costs: CostModel = field(default_factory=CostModel)
    model: ModelConfig = field(default_factory=ModelConfig)
    fill: Literal["cash", "benchmark"] = "cash"
    """What empty slots hold when fewer than ``top_n`` stocks qualify."""
    rank_features: bool = False
    """Feed the model per-session percentile ranks instead of raw feature values."""
    evaluate_from: str | None = None
    """ISO date: report metrics from here on (training still uses everything earlier)."""
    evaluate_to: str | None = None

    def canonical(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_canonical(cls, data: dict[str, Any]) -> "BacktestConfig":
        """Inverse of ``canonical``: a stored config back into a config."""
        return cls(
            **{
                **data,
                "costs": CostModel(**data["costs"]),
                "model": ModelConfig(**data["model"]),
            }
        )


def cache_key(snapshot_id: str, config: BacktestConfig, code_version: str, seed: int) -> str:
    """Identity of a run: same key, same result."""
    body = json.dumps(
        {"snapshot": snapshot_id, "config": config.canonical(), "code": code_version, "seed": seed},
        sort_keys=True,
    )
    return hashlib.sha256(body.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class BacktestResult:
    report: BacktestReport
    predictions: pd.DataFrame
    """Every out-of-sample score: symbol, as_of_date, score, eligible, target, fwd_excess."""
    folds: int
    horizon: int = 1

    def metrics(self) -> dict[str, Any]:
        """JSON-ready summary, stored in derived.backtest_runs."""
        summary: dict[str, Any] = self.report.summary()
        sessions = self.report.net_returns.index
        summary |= {
            "folds": self.folds,
            "oos_start": str(sessions[0]),
            "oos_end": str(sessions[-1]),
            "predictions": len(self.predictions),
            "rank_ic": rank_ic(self.predictions, step=self.horizon),
        }
        known = self.predictions.dropna(subset=["target"])
        if "prob" in known and len(known):
            rel = reliability(known["prob"].to_numpy(), known["target"].to_numpy())
            summary["calibration"] = {"brier": round(rel.brier, 6), "ece": round(rel.ece, 6)}
        return summary


def _scores(data: pd.DataFrame, config: BacktestConfig, seed: int) -> tuple[pd.DataFrame, int]:
    sessions = sorted(data["as_of_date"].unique())
    folds = walk_forward(
        sessions,
        min_train=config.min_train_sessions,
        test_size=config.test_size,
        embargo=config.horizon,
    )
    if not folds:
        raise ValueError(
            f"{len(sessions)} sessions can't fill {config.min_train_sessions} training sessions"
        )
    parts = []
    for fold in folds:
        test = data[data["as_of_date"].isin(fold.test)]
        outcome = test[["symbol", "as_of_date", "target", "fwd_excess"]]
        if config.strategy == "baseline":
            scored = baseline_signals(test).merge(outcome, on=["symbol", "as_of_date"])
            scored["eligible"] = scored["direction"] == LONG
        else:
            train = data[data["as_of_date"].isin(fold.train)]
            model = fit_calibrated(
                train,
                embargo=config.horizon,
                config=config.model,
                seed=seed,
                rank_features=config.rank_features,
            )
            scored = outcome.copy()
            scored["prob"] = model.predict_proba(test)
            scored["score"] = scored["prob"]
            scored["eligible"] = scored["prob"] > 0.5  # expected to beat the benchmark
        parts.append(scored)
    return pd.concat(parts, ignore_index=True), len(folds)


def rank_ic(predictions: pd.DataFrame, step: int = 1) -> dict[str, float]:
    """Mean per-session Spearman correlation of score with the realized excess return.

    The standard measure of a cross-sectional signal, independent of
    portfolio construction. ``t`` is the mean over its standard error,
    computed on sessions ``step`` apart: with an h-session label, adjacent
    sessions share h-1 days of the same returns, and counting them all would
    overstate t (by up to sqrt(h)). Pass the label horizon.
    """
    known = predictions.dropna(subset=["fwd_excess"])
    per_day = known.groupby("as_of_date")[["score", "fwd_excess"]].apply(
        lambda g: g["score"].rank().corr(g["fwd_excess"].rank()) if len(g) > 2 else np.nan
    )
    per_day = per_day.dropna().sort_index().iloc[::step]
    if len(per_day) < 2:
        return {"mean": 0.0, "t": 0.0, "sessions": len(per_day)}
    mean = float(per_day.mean())
    t = mean / float(per_day.std(ddof=1)) * np.sqrt(len(per_day))
    return {"mean": round(mean, 6), "t": round(float(t), 3), "sessions": len(per_day)}


def target_weights(
    scores: pd.DataFrame,
    sessions: list[Any],
    top_n: int,
    rebalance_every: int,
    fill_symbol: str | None = None,
) -> pd.DataFrame:
    """Equal weights in the ``top_n`` best eligible scores, refreshed every ``rebalance_every``.

    Ties are broken by symbol so the choice is deterministic. Unfilled slots
    stay in cash, or go to ``fill_symbol`` (the benchmark) when given.
    """
    rebalance_days = sessions[::rebalance_every]
    columns = sorted({*scores["symbol"], *([fill_symbol] if fill_symbol else [])})
    weights = pd.DataFrame(0.0, index=rebalance_days, columns=columns)
    eligible = scores[scores["eligible"]]
    for day in rebalance_days:
        today = eligible[eligible["as_of_date"] == day]
        best = today.sort_values(["score", "symbol"], ascending=[False, True]).head(top_n)
        weights.loc[day, list(best["symbol"])] = 1.0 / top_n
        if fill_symbol:
            weights.loc[day, fill_symbol] = (top_n - len(best)) / top_n
    held: pd.DataFrame = weights.reindex(sessions).ffill().fillna(0.0)
    return held


def _in_window(day: Any, config: BacktestConfig) -> bool:
    iso = str(day)
    return (config.evaluate_from is None or iso >= config.evaluate_from) and (
        config.evaluate_to is None or iso <= config.evaluate_to
    )


def run_backtest(snapshot: Snapshot, config: BacktestConfig, seed: int = 0) -> BacktestResult:
    benchmark = str(snapshot.manifest["benchmark"])
    label_frame = labels(snapshot.prices, benchmark, config.horizon)
    candidates = snapshot.features[snapshot.features["symbol"] != benchmark]
    if "in_universe" in candidates:  # index membership as of each session
        candidates = candidates[candidates["in_universe"]]
    data = candidates.merge(label_frame, on=["symbol", "as_of_date"], how="left")
    scores, n_folds = _scores(data, config, seed)

    closes = wide_closes(snapshot.prices)
    oos = sorted(d for d in closes.index if d >= scores["as_of_date"].min())
    oos = [d for d in oos if d <= data["as_of_date"].max()]
    fill = benchmark if config.fill == "benchmark" else None
    weights = target_weights(scores, oos, config.top_n, config.rebalance_every, fill)
    path = simulate(weights, daily_returns(closes).loc[oos])
    window = [d for d in oos if _in_window(d, config)]
    if not window:
        raise ValueError("the evaluation window has no out-of-sample sessions")
    path = BacktestPath(path.gross.loc[window], path.turnover.loc[window])
    report = build_report(path, closes.loc[window], benchmark, config.costs)
    scores = scores[[_in_window(d, config) for d in scores["as_of_date"]]]
    predictions = scores.sort_values(["as_of_date", "symbol"]).reset_index(drop=True)
    predictions["score"] = predictions["score"].astype(float).round(12)
    if "prob" in predictions:
        predictions["prob"] = np.round(predictions["prob"].astype(float), 12)
    return BacktestResult(report, predictions, n_folds, config.horizon)
