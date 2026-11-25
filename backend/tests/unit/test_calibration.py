import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.ml.calibration import fit_calibrated, fit_isotonic, reliability
from tests.unit.test_lightgbm_model import synthetic


def test_reliability_known_values() -> None:
    prob = np.array([0.1, 0.1, 0.9, 0.9])
    outcome = np.array([0.0, 1.0, 1.0, 1.0])

    result = reliability(prob, outcome)

    assert result.brier == pytest.approx((0.01 + 0.81 + 0.01 + 0.01) / 4)
    assert result.ece == pytest.approx((2 * 0.4 + 2 * 0.1) / 4)
    assert result.bins["count"].tolist() == [2, 2]


@settings(max_examples=50, deadline=None)
@given(
    raw=st.lists(st.floats(0, 1), min_size=5, max_size=200),
    seed=st.integers(0, 1000),
)
def test_isotonic_output_is_a_monotonic_probability(raw: list[float], seed: int) -> None:
    rng = np.random.default_rng(seed)
    x = np.array(raw)
    y = (rng.uniform(size=len(x)) < x).astype(float)

    iso = fit_isotonic(x, y)
    grid = np.linspace(-0.5, 1.5, 101)  # includes values outside the fitted range
    out = iso.predict(grid)

    assert ((out >= 0) & (out <= 1)).all()
    assert (np.diff(out) >= -1e-12).all()


def test_isotonic_fixes_overconfident_scores() -> None:
    rng = np.random.default_rng(11)
    true_p = rng.uniform(0.2, 0.8, 20_000)
    logit = np.log(true_p / (1 - true_p))
    raw = 1 / (1 + np.exp(-4 * logit))  # pushes every score towards 0 or 1
    outcome = (rng.uniform(size=true_p.size) < true_p).astype(float)
    fit, check = slice(0, 10_000), slice(10_000, None)

    iso = fit_isotonic(raw[fit], outcome[fit])
    before = reliability(raw[check], outcome[check])
    after = reliability(iso.predict(raw[check]), outcome[check])

    assert before.ece > 0.15
    assert after.ece < 0.02
    assert after.brier < before.brier


def test_calibrated_model_is_reliable_out_of_sample() -> None:
    data = synthetic(n_days=400, seed=5)
    days = sorted(data["as_of_date"].unique())
    train = data[data["as_of_date"].isin(days[:300])]
    test = data[data["as_of_date"].isin(days[305:])]

    calibrated = fit_calibrated(train, embargo=5, seed=3)
    prob = calibrated.predict_proba(test)

    assert ((prob >= 0) & (prob <= 1)).all()
    assert reliability(prob, test["target"].to_numpy()).ece < 0.05


def test_too_little_history_is_refused() -> None:
    tiny = pd.DataFrame({"symbol": ["A"] * 3, "as_of_date": [1, 2, 3], "target": [0.0, 1.0, 0.0]})
    with pytest.raises(ValueError, match="not enough sessions"):
        fit_calibrated(tiny, embargo=5)
