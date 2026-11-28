import math

import numpy as np
import pandas as pd
import pytest

from copilot.risk.position import RiskConfig, market_risk, size_signals

CONFIG = RiskConfig()


def closes(n: int = 300) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "CALM": 100 * np.exp(np.cumsum(rng.normal(0, 0.005, n))),
            "WILD": 100 * np.exp(np.cumsum(rng.normal(0, 0.03, n))),
            "NEW": [math.nan] * (n - 20) + [50.0] * 20,
        }
    )


def today() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["CALM", "WILD", "NEW"],
            "close": [100.0, 100.0, 50.0],
            "atr_14_pct": [0.01, 0.04, math.nan],
        }
    )


def test_market_risk_per_stock() -> None:
    market = market_risk(closes(), today(), {"CALM": 0.10, "WILD": 0.50}, {"NEW": 0.30}, CONFIG)
    calm, wild, new = market.loc["CALM"], market.loc["WILD"], market.loc["NEW"]
    assert calm["vol_source"] == "model"
    assert calm["target_weight"] == CONFIG.max_weight  # 0.02 / 0.10 = 0.2, capped
    assert wild["target_weight"] == pytest.approx(0.02 / 0.50)
    assert new["vol_source"] == "ewma"
    assert wild["var"] > calm["var"] > 0
    assert wild["cvar"] >= wild["var"]
    assert math.isnan(new["var"])  # 20 sessions: too short for a VaR
    assert calm["stop_price"] == pytest.approx(100 * (1 - 2.5 * 0.01))
    assert math.isnan(new["stop_price"])  # no ATR, no stop


def test_no_forecast_means_zero_target() -> None:
    market = market_risk(closes(), today(), {}, {}, CONFIG)
    assert (market["target_weight"] == 0).all()
    assert market["vol_source"].isna().all()


def signals(model_version: str, directions: list[str], probs: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["CALM", "WILD", "NEW"],
            "model_version": model_version,
            "direction": directions,
            "prob": probs,
        }
    )


def market() -> pd.DataFrame:
    return pd.DataFrame(
        {"target_weight": [0.08, 0.04, 0.05], "stop_distance": [0.025, 0.10, math.nan]},
        index=pd.Index(["CALM", "WILD", "NEW"], name="symbol"),
    )


def test_only_long_signals_get_a_weight() -> None:
    sized = size_signals(
        signals("baseline@1", ["long", "avoid", "neutral"], [math.nan] * 3),
        market(),
        {},
        CONFIG,
    )
    assert sized["weight"].tolist() == pytest.approx([0.08, 0.0, 0.0])
    assert sized["drawdown_at_stop"].iloc[0] == pytest.approx(0.08 * 0.025)
    assert math.isnan(sized["drawdown_at_stop"].iloc[2])


def test_kelly_limits_a_weak_edge() -> None:
    # p = 0.56: quarter Kelly = 0.25 * 0.12 = 0.03, below CALM's 0.08 risk budget.
    sized = size_signals(
        signals("lgbm@1", ["long", "long", "long"], [0.56, 0.9, 0.56]), market(), {}, CONFIG
    )
    assert sized["weight"].tolist() == pytest.approx([0.03, 0.04, 0.03])


def test_constraints_apply_per_model_version() -> None:
    both = pd.concat(
        [
            signals("baseline@1", ["long"] * 3, [math.nan] * 3),
            signals("lgbm@1", ["long"] * 3, [math.nan] * 3),
        ],
        ignore_index=True,
    )
    tight = RiskConfig(max_sector=0.10)
    sized = size_signals(both, market(), {"CALM": "A", "WILD": "A", "NEW": "B"}, tight)
    for _, book in sized.groupby("model_version"):
        sector_a = book[book["symbol"].isin(["CALM", "WILD"])]["weight"].sum()
        assert sector_a == pytest.approx(0.10)  # 0.12 scaled down, not merged across models
        assert book.loc[book["symbol"] == "NEW", "weight"].item() == pytest.approx(0.05)
    assert sized["weight"].notna().all()
