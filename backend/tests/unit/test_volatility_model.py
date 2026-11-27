import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain.labels import forward_volatility
from copilot.ml.volatility import evaluate_volatility, ewma_volatility, qlike


def test_forward_volatility_uses_the_next_sessions_only() -> None:
    closes = pd.DataFrame({"A": 100 * np.exp(np.cumsum(np.r_[0, [0.01, -0.02, 0.03, 0.0, 0.01]]))})
    label = forward_volatility(closes, horizon=3)["A"]
    expected = np.std([0.01, -0.02, 0.03], ddof=1) * np.sqrt(252)
    assert label.iloc[0] == pytest.approx(expected)
    assert label.iloc[-3:].isna().all()


@settings(max_examples=50, deadline=None)
@given(path=st.lists(st.floats(1, 1_000), min_size=12, max_size=30), t=st.integers(0, 8))
def test_forward_volatility_ignores_prices_outside_its_span(path: list[float], t: int) -> None:
    closes = pd.DataFrame({"A": path})
    before = forward_volatility(closes, 3)["A"].iloc[t]
    changed = closes.copy()
    outside = [i for i in range(len(path)) if not t <= i <= t + 3]
    changed.loc[outside, "A"] *= 1.7
    after = forward_volatility(changed, 3)["A"].iloc[t]
    assert after == pytest.approx(before, nan_ok=True)


def test_ewma_of_constant_moves_is_that_move() -> None:
    closes = pd.DataFrame({"A": 100 * np.exp(np.arange(80) * 0.01)})
    assert ewma_volatility(closes)["A"].iloc[-1] == pytest.approx(0.01 * np.sqrt(252))
    assert ewma_volatility(closes)["A"].iloc[:63].isna().all()


def test_qlike_is_zero_only_for_a_perfect_forecast() -> None:
    realized = np.array([0.2, 0.3])
    assert qlike(realized, realized) == pytest.approx([0, 0])
    assert (qlike(realized * 1.5, realized) > 0).all()
    assert (qlike(realized / 1.5, realized) > qlike(realized * 1.5, realized)).all()  # asymmetric


def synthetic_vol_panel(n_days: int = 1000, n_symbols: int = 40, seed: int = 0) -> pd.DataFrame:
    """Volatility mean-reverts to a per-stock level that one feature reveals."""
    rng = np.random.default_rng(seed)
    days = [d.date() for d in pd.bdate_range("2018-01-01", periods=n_days)]
    level = rng.uniform(0.15, 0.6, n_symbols)  # long-run annual vol per stock
    log_vol = np.log(level) + rng.normal(0, 0.4, n_symbols)
    sigma = np.empty((n_days, n_symbols))
    for t in range(n_days):
        log_vol = log_vol + 0.03 * (np.log(level) - log_vol) + rng.normal(0, 0.08, n_symbols)
        sigma[t] = np.exp(log_vol)
    returns = rng.normal(0, sigma / np.sqrt(252))
    closes = pd.DataFrame(
        100 * np.exp(np.cumsum(returns, axis=0)),
        index=days,
        columns=[f"V{i}" for i in range(n_symbols)],
    )
    trailing = (closes / closes.shift(1)).apply(np.log).rolling(21).std() * np.sqrt(252)
    frame = pd.DataFrame(
        {
            "fwd_vol": forward_volatility(closes, 21).stack(future_stack=True),
            "vol_21d": trailing.stack(future_stack=True),
            "ewma_vol": ewma_volatility(closes).stack(future_stack=True),
            "beta_63": pd.DataFrame(
                np.tile(level, (n_days, 1)), index=days, columns=closes.columns
            ).stack(future_stack=True),  # stands in for a slow-moving stock characteristic
        }
    )
    frame.index.names = ["as_of_date", "symbol"]
    return frame.reset_index()


def test_model_beats_naive_when_volatility_mean_reverts() -> None:
    result = evaluate_volatility(synthetic_vol_panel(), min_train_sessions=300, test_size=100)

    assert result.scores["model"].qlike < result.scores["naive"].qlike
    assert result.dm_t["naive"] > 2
    assert result.scores["model"].qlike < result.scores["ewma"].qlike
    assert result.folds >= 5


def test_evaluation_is_deterministic() -> None:
    panel = synthetic_vol_panel(n_days=500)
    first = evaluate_volatility(panel, min_train_sessions=300, test_size=100).summary()
    second = evaluate_volatility(
        panel.sample(frac=1, random_state=1), min_train_sessions=300, test_size=100
    ).summary()
    assert first == second
    assert first["sessions"] > 0
    assert isinstance(first["scores"], dict)
