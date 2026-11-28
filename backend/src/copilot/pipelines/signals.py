"""Daily signals from the feature store (derived data from derived data).

For session T, with knowledge cutoff K:
- only S&P 500 members of each session are trained on and scored;
- the baseline scores every member (no training needed);
- the LightGBM model is fitted on the history whose labels were already
  realized by T (labels need T+h prices, which simply don't exist yet for
  the last h sessions), calibrated on its most recent slice, and scores T.
  With too little history the model is skipped and only the baseline runs;
- every signal gets its risk and size (ADR-020): the volatility model is
  fitted the same way on realized 21-session volatility and forecasts T,
  with EWMA as the fallback; then VaR/CVaR, an ATR stop, a
  volatility-targeted and Kelly-capped weight, and the portfolio
  constraints per model version (``copilot.risk.position``).

Every signal records the feature row it came from (version and input
hash) and K, so it can be traced and recomputed.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.labels import DEFAULT_HORIZON, forward_volatility, labels, wide_closes
from copilot.ml import model as lgbm
from copilot.ml.calibration import fit_calibrated
from copilot.ml.volatility import ewma_volatility, fit_volatility_model
from copilot.repositories.features import FeatureReader
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.prices import PriceReader
from copilot.repositories.signals import SignalWriter
from copilot.risk.position import RiskConfig, market_risk, size_signals
from copilot.signals import baseline
from copilot.signals.baseline import AVOID, LONG, NEUTRAL

log = structlog.get_logger()

PIPELINE_VERSION = "signals@2"
"""signals@2 adds risk and size. Bump it when RiskConfig or the sizing rules change."""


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
    risk: RiskConfig = field(default_factory=RiskConfig)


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


def _finite(value: Any) -> float | None:
    """NaN and inf become NULL: the schema's range checks reject NaN."""
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _volatility_forecasts(
    features: pd.DataFrame, closes: pd.DataFrame, day: date, config: SignalConfig
) -> tuple[dict[str, float], dict[str, float]]:
    """(model forecast, EWMA) per symbol for ``day``. No model with too little history."""
    extra = pd.DataFrame(
        {
            "ewma_vol": ewma_volatility(closes).stack(future_stack=True),
            "fwd_vol": forward_volatility(closes).stack(future_stack=True),
        }
    )
    extra.index.names = ["as_of_date", "symbol"]
    panel = features.merge(extra.reset_index(), on=["symbol", "as_of_date"], how="left")
    today = panel[panel["as_of_date"] == day]
    ewma = {str(s): float(v) for s, v in zip(today["symbol"], today["ewma_vol"], strict=True)}
    train = panel[(panel["as_of_date"] < day) & panel["fwd_vol"].notna()]
    if train["as_of_date"].nunique() < config.min_train_sessions:
        log.info("signals_vol_model_skipped", day=str(day))
        return {}, ewma
    model = fit_volatility_model(train, seed=config.seed)
    forecast = model.predict(today)
    return {str(s): float(v) for s, v in zip(today["symbol"], forecast, strict=True)}, ewma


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
        instruments = {i.symbol: i for i in await InstrumentRepository(s).all()}
    sectors = {symbol: i.sector for symbol, i in instruments.items()}
    # Train and score only S&P 500 members of each session, as the backtest does:
    # other stocks with features (former members, reused tickers, ETFs) are not
    # in the universe, and today's members would be look-ahead for past sessions.
    member = [
        symbol != config.benchmark
        and symbol in instruments
        and instruments[symbol].in_sp500_on(day_)
        for symbol, day_ in zip(features["symbol"], features["as_of_date"], strict=True)
    ]
    features = features[member]
    if day not in set(features["as_of_date"]):
        log.warning("signals_no_members", day=str(day))
        return SignalReport(day, 0, 0, 0)
    today = features[features["as_of_date"] == day]
    lineage: dict[Any, dict[Any, Any]] = today.set_index("symbol")[
        ["instrument_id", "version", "input_snapshot_id", "incomplete"]
    ].to_dict("index")

    raw_close = prices[prices["bar_date"] == day].set_index("symbol")["close"]
    prices = prices[["symbol", "bar_date", "adj_close"]].assign(
        adj_close=prices["adj_close"].fillna(prices["close"])
    )

    base = baseline.baseline_signals(today).assign(
        prob=float("nan"), model_version=baseline.MODEL_VERSION
    )
    scored_parts = [base[["symbol", "model_version", "direction", "score", "prob"]]]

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
        scored["model_version"] = lgbm.MODEL_VERSION
        if scored["prob"].nunique() <= 1:  # calibration gave every member the same odds
            log.warning(
                "signals_model_uninformative",
                day=str(day),
                calibration_ic=round(model.calibration_ic, 4),
                prob=float(scored["prob"].iloc[0]),
            )
        scored_parts.append(scored[["symbol", "model_version", "direction", "score", "prob"]])
    else:
        log.info("signals_model_skipped", day=str(day), labelled_sessions=labelled_sessions)

    closes = wide_closes(prices)
    model_vol, ewma_vol = _volatility_forecasts(features, closes, day, config)
    stock_risk = market_risk(
        closes.loc[closes.index <= day],
        today.assign(close=today["symbol"].map(raw_close))[["symbol", "close", "atr_14_pct"]],
        model_vol,
        ewma_vol,
        config.risk,
    )
    sized = size_signals(
        pd.concat(scored_parts, ignore_index=True), stock_risk, sectors, config.risk
    )

    rows = []
    for r in sized.to_dict("records"):
        source = lineage[r["symbol"]]
        risk = stock_risk.loc[r["symbol"]]
        rows.append(
            {
                "instrument_id": int(source["instrument_id"]),
                "as_of_date": day,
                "model_version": r["model_version"],
                "direction": r["direction"],
                "score": float(r["score"]),
                "prob": _finite(r["prob"]),
                "incomplete": bool(source["incomplete"]),
                "feature_version": int(source["version"]),
                "input_snapshot_id": str(source["input_snapshot_id"]),
                "pipeline_version": PIPELINE_VERSION,
                "knowledge_cutoff": knowledge_cutoff,
                "vol_forecast": _finite(risk["vol_forecast"]),
                "vol_source": risk["vol_source"] if isinstance(risk["vol_source"], str) else None,
                "var_confidence": config.risk.var_confidence,
                "var": _finite(risk["var"]),
                "cvar": _finite(risk["cvar"]),
                "stop_price": _finite(risk["stop_price"]),
                "stop_distance": _finite(risk["stop_distance"]),
                "weight": float(r["weight"]),
                "drawdown_at_stop": _finite(r["drawdown_at_stop"]),
            }
        )

    async with sessions() as s, s.begin():
        written = await SignalWriter(s).write(rows)
    counts = sized["model_version"].value_counts()
    n_base, n_model = (
        int(counts.get(baseline.MODEL_VERSION, 0)),
        int(counts.get(lgbm.MODEL_VERSION, 0)),
    )
    log.info(
        "signals_generated",
        day=str(day),
        baseline=n_base,
        model=n_model,
        vol_model=bool(model_vol),
        gross={str(k): float(v) for k, v in sized.groupby("model_version")["weight"].sum().items()},
    )
    return SignalReport(day, n_base, n_model, written)
