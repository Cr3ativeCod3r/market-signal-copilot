from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain.labels import forward_returns, labels

DAYS = [date(2025, 1, 1) + timedelta(days=i) for i in range(30)]


def long_prices(paths: dict[str, list[float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"symbol": s, "bar_date": d, "adj_close": p}
            for s, path in paths.items()
            for d, p in zip(DAYS, path, strict=False)
        ]
    )


def test_forward_return_known_values() -> None:
    closes = pd.DataFrame({"A": [100.0, 110.0, 99.0, 121.0]})
    fwd = forward_returns(closes, horizon=2)
    assert fwd["A"].iloc[0] == pytest.approx(-0.01)
    assert fwd["A"].iloc[1] == pytest.approx(0.1)
    assert fwd["A"].iloc[2:].isna().all()  # no future yet


def test_excess_and_target_against_the_benchmark() -> None:
    prices = long_prices({"A": [100, 105, 110], "B": [100, 100, 101], "SPY": [100, 102, 104]})
    out = labels(prices, "SPY", horizon=2).set_index(["symbol", "as_of_date"])

    assert out.loc[("A", DAYS[0]), "fwd_excess"] == pytest.approx(0.10 - 0.04)
    assert out.loc[("A", DAYS[0]), "target"] == 1
    assert out.loc[("B", DAYS[0]), "target"] == 0
    assert np.isnan(out.loc[("A", DAYS[1]), "target"])
    assert "SPY" not in out.index.get_level_values("symbol")


def test_missing_benchmark_is_an_error() -> None:
    with pytest.raises(ValueError, match="benchmark"):
        labels(long_prices({"A": [1, 2, 3]}), "SPY")


@settings(max_examples=80, deadline=None)
@given(
    path=st.lists(st.floats(1, 1_000), min_size=12, max_size=30),
    t=st.integers(0, 11),
    horizon=st.integers(1, 5),
    noise=st.floats(0.5, 2.0),
)
def test_label_at_t_uses_only_t_and_t_plus_h(
    path: list[float], t: int, horizon: int, noise: float
) -> None:
    closes = pd.DataFrame({"A": path})
    baseline = forward_returns(closes, horizon)["A"].iloc[t]
    perturbed = closes.copy()
    outside = [i for i in range(len(path)) if i not in (t, t + horizon)]
    perturbed.loc[outside, "A"] *= noise

    after = forward_returns(perturbed, horizon)["A"].iloc[t]
    assert after == baseline or (np.isnan(after) and np.isnan(baseline))
