"""Daily signals from the feature store (derived data from derived data).

For session T, with knowledge cutoff K:
- the baseline scores every stock (no training needed);
- the LightGBM model is fitted on the history whose labels were already
  realized by T (labels need T+h prices, which simply don't exist yet for
  the last h sessions), calibrated on its most recent slice, and scores T.
  With too little history the model is skipped and only the baseline runs.

Every signal records the feature row it came from (version and input
hash) and K, so it can be traced and recomputed.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.labels import DEFAULT_HORIZON, labels
from copilot.ml import model as lgbm
from copilot.ml.calibration import fit_calibrated
from copilot.repositories.features import FeatureReader
from copilot.repositories.prices import PriceReader
from copilot.repositories.signals import SignalWriter
from copilot.signals import baseline
from copilot.signals.baseline import AVOID, LONG, NEUTRAL

log = structlog.get_logger()

PIPELINE_VERSION = "signals@1"


@dataclass(frozen=True, slots=True)
class SignalConfig:
    benchmark: str = "SPY"
    horizon: int = DEFAULT_HORIZON
    history: timedelta = timedelta(days=4 * 365)
    """How far back training data reaches."""
    min_train_sessions: int = 504
    long_above: float = 0.55
    avoid_below: float = 0.45
    seed: int = 0


@dataclass(frozen=True, slots=True)
class SignalReport:
    day: date
    baseline: int
    model: int
    written: int


def _direction(prob: float, config: SignalConfig) -> str:
    if prob >= config.long_above:
        return LONG
    return AVOID if prob <= config.avoid_below else NEUTRAL


async def generate_signals(
    sessions: async_sessionmaker[AsyncSession],
    day: date,
    knowledge_cutoff: datetime,
    config: SignalConfig | None = None,
) -> SignalReport:
    config = config or SignalConfig()
    async with sessions() as s:
        features = await FeatureReader(s).frame(
            day - config.history, day, knowledge_cutoff, lineage=True
        )
        if features.empty or day not in set(features["as_of_date"]):
            log.warning("signals_no_features", day=str(day))
            return SignalReport(day, 0, 0, 0)
        symbols = sorted({*features["symbol"], config.benchmark})
        prices = await PriceReader(s).bars_as_of(
            symbols, day - config.history, day, knowledge_cutoff
        )
    features = features[features["symbol"] != config.benchmark]
    today = features[features["as_of_date"] == day]
    lineage: dict[Any, dict[Any, Any]] = today.set_index("symbol")[
        ["instrument_id", "version", "input_snapshot_id", "incomplete"]
    ].to_dict("index")

    def rows(scored: pd.DataFrame, model_version: str) -> list[dict[str, Any]]:
        out = []
        for r in scored.to_dict("records"):
            source = lineage[r["symbol"]]
            out.append(
                {
                    "instrument_id": int(source["instrument_id"]),
                    "as_of_date": day,
                    "model_version": model_version,
                    "direction": r["direction"],
                    "score": float(r["score"]),
                    "prob": None if pd.isna(r["prob"]) else float(r["prob"]),
                    "incomplete": bool(source["incomplete"]),
                    "feature_version": int(source["version"]),
                    "input_snapshot_id": str(source["input_snapshot_id"]),
                    "pipeline_version": PIPELINE_VERSION,
                    "knowledge_cutoff": knowledge_cutoff,
                }
            )
        return out

    base = baseline.baseline_signals(today).assign(prob=float("nan"))
    output = rows(base, baseline.MODEL_VERSION)

    model_rows: list[dict[str, Any]] = []
    prices = prices[["symbol", "bar_date", "adj_close"]].assign(
        adj_close=prices["adj_close"].fillna(prices["close"])
    )
    history = features.merge(
        labels(prices, config.benchmark, config.horizon), on=["symbol", "as_of_date"], how="left"
    )
    labelled_sessions = history.dropna(subset=["target"])["as_of_date"].nunique()
    if labelled_sessions >= config.min_train_sessions:
        train = history[history["as_of_date"] < day]
        model = fit_calibrated(train, embargo=config.horizon, seed=config.seed)
        scored = today[["symbol"]].copy()
        scored["prob"] = model.predict_proba(today)
        scored["score"] = scored["prob"]
        scored["direction"] = [_direction(p, config) for p in scored["prob"]]
        model_rows = rows(scored, lgbm.MODEL_VERSION)
    else:
        log.info("signals_model_skipped", day=str(day), labelled_sessions=labelled_sessions)

    async with sessions() as s, s.begin():
        written = await SignalWriter(s).write(output + model_rows)
    log.info("signals_generated", day=str(day), baseline=len(output), model=len(model_rows))
    return SignalReport(day, len(output), len(model_rows), written)
