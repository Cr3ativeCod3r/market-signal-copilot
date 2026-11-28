import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.risk.var import historical_tail_risk

returns_lists = st.lists(
    st.floats(min_value=-0.5, max_value=0.5, allow_nan=False, allow_infinity=False),
    min_size=20,
    max_size=300,
)
confidences = st.floats(min_value=0.5, max_value=0.999)


def test_known_values() -> None:
    risk = historical_tail_risk([-0.10, -0.05, 0.0, 0.05, 0.10], 0.8, min_observations=5)
    assert risk is not None
    assert risk.var == pytest.approx(0.06)  # 4 * 0.8 = 3.2 -> 0.05 + 0.2 * 0.05
    assert risk.cvar == pytest.approx(0.10)
    assert risk.observations == 5


def test_drops_missing_sessions() -> None:
    risk = historical_tail_risk([-0.02, math.nan, 0.01, math.nan], 0.5, min_observations=2)
    assert risk is not None
    assert risk.observations == 2


def test_short_history_has_no_estimate() -> None:
    assert historical_tail_risk([0.01] * 9, 0.95, min_observations=10) is None
    assert historical_tail_risk([math.nan] * 30, 0.95, min_observations=10) is None


@pytest.mark.parametrize("confidence", [0.0, 1.0, -0.1, 1.5])
def test_rejects_confidence_outside_unit_interval(confidence: float) -> None:
    with pytest.raises(ValueError, match="confidence"):
        historical_tail_risk([0.01] * 30, confidence, min_observations=10)


def test_rejects_non_positive_min_observations() -> None:
    with pytest.raises(ValueError, match="min_observations"):
        historical_tail_risk([0.01] * 30, 0.95, min_observations=0)


def test_all_gains_give_negative_var() -> None:
    risk = historical_tail_risk([0.01, 0.02, 0.03], 0.9, min_observations=3)
    assert risk is not None
    assert risk.var < 0  # reported, not clipped


@settings(max_examples=200, deadline=None)
@given(returns=returns_lists, low=confidences, high=confidences)
def test_var_and_cvar_rise_with_confidence(returns: list[float], low: float, high: float) -> None:
    low, high = sorted((low, high))
    a = historical_tail_risk(returns, low, min_observations=1)
    b = historical_tail_risk(returns, high, min_observations=1)
    assert a is not None
    assert b is not None
    assert b.var >= a.var - 1e-12
    assert b.cvar >= a.cvar - 1e-12


@settings(max_examples=200, deadline=None)
@given(returns=returns_lists, confidence=confidences)
def test_cvar_is_at_least_var(returns: list[float], confidence: float) -> None:
    risk = historical_tail_risk(returns, confidence, min_observations=1)
    assert risk is not None
    assert risk.cvar >= risk.var - 1e-12


@settings(max_examples=100, deadline=None)
@given(
    returns=returns_lists,
    confidence=confidences,
    scale=st.floats(min_value=0.1, max_value=10),
    shift=st.floats(min_value=-0.1, max_value=0.1),
)
def test_scales_with_position_and_shifts_with_drift(
    returns: list[float], confidence: float, scale: float, shift: float
) -> None:
    """Coherence: doubling the position doubles the loss; a sure gain of a lowers it by a."""
    base = historical_tail_risk(returns, confidence, min_observations=1)
    scaled = historical_tail_risk(np.asarray(returns) * scale, confidence, min_observations=1)
    shifted = historical_tail_risk(np.asarray(returns) + shift, confidence, min_observations=1)
    assert base is not None
    assert scaled is not None
    assert shifted is not None
    assert scaled.var == pytest.approx(base.var * scale, abs=1e-9)
    assert shifted.var == pytest.approx(base.var - shift, abs=1e-9)
    assert shifted.cvar == pytest.approx(base.cvar - shift, abs=1e-9)
