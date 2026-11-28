"""Risk and size for every signal of a session.

Two stages, because most of the risk belongs to the stock, not the
signal:

1. ``market_risk``, once per stock: volatility forecast (model, EWMA
   fallback), the volatility-targeted weight, historical VaR/CVaR and
   the ATR stop.
2. ``size_signals``, per model version: a weight for each signal, then
   the portfolio constraints across that model's book.

A signal's weight is 0 unless its direction is long. For a long signal
it is the volatility-targeted weight, further limited by capped Kelly
when the model gives a probability: the smaller of "the size this
stock's risk allows" and "the size this edge justifies". The rule-based
baseline has no probability, so only its risk limits its size.

The parameters are code, not environment settings, on purpose: they
shape derived data, so changing them must change ``PIPELINE_VERSION``
in the signal pipeline. Otherwise two runs over the same inputs could
silently disagree.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from copilot.risk.constraints import apply_constraints
from copilot.risk.sizing import capped_kelly, volatility_target
from copilot.risk.stops import atr_stop
from copilot.risk.var import historical_tail_risk

LONG = "long"


@dataclass(frozen=True, slots=True)
class RiskConfig:
    position_vol_target: float = 0.02
    """Annualized volatility each position adds to the portfolio: 2% means
    a 20%-volatility stock gets a 10% weight. About 20 such positions give
    a book near a typical stock index's risk."""
    vol_floor: float = 0.05
    max_weight: float = 0.10
    max_sector: float = 0.25
    max_gross: float = 1.0
    kelly_fraction: float = 0.25
    kelly_payoff_ratio: float = 1.0
    """Beat-the-benchmark bets are treated as symmetric: a win and a loss
    of the same expected size."""
    var_confidence: float = 0.95
    var_window: int = 252
    var_min_observations: int = 126
    atr_multiple: float = 2.5


MARKET_COLUMNS = (
    "vol_forecast",
    "vol_source",
    "target_weight",
    "var",
    "cvar",
    "stop_price",
    "stop_distance",
)


def market_risk(
    closes: pd.DataFrame,
    today: pd.DataFrame,
    model_vol: Mapping[str, float],
    ewma_vol: Mapping[str, float],
    config: RiskConfig,
) -> pd.DataFrame:
    """Per-stock risk for one session.

    Args:
        closes: adjusted closes, one column per symbol, sessions up to and
            including the signal day (nothing later).
        today: one row per symbol with ``symbol``, ``close`` (the raw close
            the stop is quoted against) and ``atr_14_pct``.
        model_vol: the volatility model's forecast per symbol, if any.
        ewma_vol: EWMA volatility per symbol, the fallback.
        config: risk parameters.

    Returns:
        Indexed by symbol, with ``MARKET_COLUMNS``. Values are NaN (and
        ``vol_source`` None) where they can't be computed.
    """
    returns = closes.pct_change(fill_method=None).iloc[-config.var_window :]
    records = []
    for symbol, close, atr in zip(
        today["symbol"].astype(str),
        today["close"].to_numpy(dtype=float),
        today["atr_14_pct"].to_numpy(dtype=float),
        strict=True,
    ):
        target = volatility_target(
            model_vol.get(symbol),
            ewma_vol.get(symbol),
            target_vol=config.position_vol_target,
            max_weight=config.max_weight,
            vol_floor=config.vol_floor,
        )
        tail = (
            historical_tail_risk(
                returns[symbol].to_numpy(),
                config.var_confidence,
                config.var_min_observations,
            )
            if symbol in returns
            else None
        )
        stop = (
            atr_stop(float(close), float(atr), multiple=config.atr_multiple)
            if math.isfinite(close) and close > 0
            else None
        )
        records.append(
            {
                "symbol": symbol,
                "vol_forecast": target.volatility if target else math.nan,
                "vol_source": target.source if target else None,
                "target_weight": target.weight if target else 0.0,
                "var": tail.var if tail else math.nan,
                "cvar": tail.cvar if tail else math.nan,
                "stop_price": stop.price if stop else math.nan,
                "stop_distance": stop.distance if stop else math.nan,
            }
        )
    return pd.DataFrame.from_records(records, columns=["symbol", *MARKET_COLUMNS]).set_index(
        "symbol"
    )


def size_signals(
    signals: pd.DataFrame,
    market: pd.DataFrame,
    sectors: Mapping[str, str | None],
    config: RiskConfig,
) -> pd.DataFrame:
    """A constrained weight and the drawdown at its stop for every signal.

    Args:
        signals: ``symbol``, ``model_version``, ``direction`` and ``prob``
            (NaN when the model has none).
        market: output of ``market_risk`` for the same session.
        sectors: sector per symbol, for the sector cap.
        config: risk parameters.

    Returns:
        ``signals`` with ``weight`` (never NaN) and ``drawdown_at_stop``
        (NaN without a stop) added; each model version's weights satisfy
        the portfolio constraints on their own.
    """
    out = signals.copy()
    target = out["symbol"].map(market["target_weight"]).fillna(0.0)
    kelly = [
        capped_kelly(
            float(p),
            payoff_ratio=config.kelly_payoff_ratio,
            fraction=config.kelly_fraction,
            cap=config.max_weight,
        )
        if pd.notna(p)
        else math.inf
        for p in out["prob"]
    ]
    proposed = np.where(out["direction"] == LONG, np.minimum(target, kelly), 0.0)
    out["weight"] = 0.0
    for _, group in out.assign(proposed=proposed).groupby("model_version"):
        constrained = apply_constraints(
            dict(zip(group["symbol"], group["proposed"], strict=True)),
            sectors,
            max_weight=config.max_weight,
            max_sector=config.max_sector,
            max_gross=config.max_gross,
        )
        out.loc[group.index, "weight"] = group["symbol"].map(constrained).to_numpy()
    # Weight times distance to the stop, as in ``stops.drawdown_at_stop``,
    # vectorized; NaN where the stock has no stop.
    out["drawdown_at_stop"] = out["weight"] * out["symbol"].map(market["stop_distance"])
    return out
