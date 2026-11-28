import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.risk.sizing import capped_kelly, volatility_target

LIMITS = {"target_vol": 0.15, "max_weight": 0.10, "vol_floor": 0.05}
vols = st.floats(min_value=0.001, max_value=5.0)


def test_known_value() -> None:
    result = volatility_target(0.30, 0.25, target_vol=0.15, max_weight=1.0, vol_floor=0.05)
    assert result is not None
    assert result.weight == pytest.approx(0.5)
    assert result.volatility == 0.30
    assert result.source == "model"


@pytest.mark.parametrize("model_vol", [None, math.nan, 0.0, -0.2, math.inf])
def test_falls_back_to_ewma_when_model_forecast_is_unusable(model_vol: float | None) -> None:
    result = volatility_target(model_vol, 0.30, target_vol=0.15, max_weight=1.0, vol_floor=0.05)
    assert result is not None
    assert result.source == "ewma"
    assert result.weight == pytest.approx(0.5)


def test_no_forecast_means_no_size() -> None:
    assert volatility_target(None, math.nan, **LIMITS) is None


def test_floor_stops_a_tiny_forecast_from_maxing_out() -> None:
    result = volatility_target(0.001, None, target_vol=0.15, max_weight=10.0, vol_floor=0.05)
    assert result is not None
    assert result.volatility == 0.05
    assert result.weight == pytest.approx(3.0)


@pytest.mark.parametrize("name", sorted(LIMITS))
def test_rejects_non_positive_limits(name: str) -> None:
    with pytest.raises(ValueError, match=name):
        volatility_target(0.2, 0.2, **{**LIMITS, name: 0.0})


@settings(max_examples=300, deadline=None)
@given(low=vols, high=vols)
def test_size_shrinks_as_volatility_rises(low: float, high: float) -> None:
    low, high = sorted((low, high))
    calm = volatility_target(low, None, **LIMITS)
    wild = volatility_target(high, None, **LIMITS)
    assert calm is not None
    assert wild is not None
    assert wild.weight <= calm.weight


@settings(max_examples=300, deadline=None)
@given(
    model_vol=st.one_of(st.none(), st.floats(allow_nan=True, allow_infinity=True)),
    ewma_vol=st.one_of(st.none(), st.floats(allow_nan=True, allow_infinity=True)),
)
def test_weight_stays_within_bounds(model_vol: float | None, ewma_vol: float | None) -> None:
    result = volatility_target(model_vol, ewma_vol, **LIMITS)
    if result is not None:
        assert 0 < result.weight <= LIMITS["max_weight"]
        assert result.volatility >= LIMITS["vol_floor"]


KELLY = {"payoff_ratio": 1.0, "fraction": 0.25, "cap": 0.05}


def test_kelly_known_value() -> None:
    # Full Kelly at p = 0.6, even payoff: 0.6 - 0.4 = 0.2; a quarter of it is 0.05.
    assert capped_kelly(0.6, payoff_ratio=1.0, fraction=0.25, cap=1.0) == pytest.approx(0.05)
    # Wins twice what it loses: 0.5 - 0.5 / 2 = 0.25.
    assert capped_kelly(0.5, payoff_ratio=2.0, fraction=1.0, cap=1.0) == pytest.approx(0.25)


def test_kelly_without_an_edge_bets_nothing() -> None:
    assert capped_kelly(0.5, **KELLY) == 0.0
    assert capped_kelly(0.3, **KELLY) == 0.0  # long-only: no short
    assert capped_kelly(math.nan, **KELLY) == 0.0


def test_kelly_cap_binds_on_a_strong_edge() -> None:
    assert capped_kelly(0.99, **KELLY) == KELLY["cap"]


@pytest.mark.parametrize(
    ("probability", "overrides", "name"),
    [
        (1.2, {}, "probability"),
        (-0.1, {}, "probability"),
        (0.6, {"payoff_ratio": 0.0}, "payoff_ratio"),
        (0.6, {"fraction": 0.0}, "fraction"),
        (0.6, {"fraction": 1.5}, "fraction"),
        (0.6, {"cap": 0.0}, "cap"),
    ],
)
def test_kelly_rejects_invalid_arguments(
    probability: float, overrides: dict[str, float], name: str
) -> None:
    with pytest.raises(ValueError, match=name):
        capped_kelly(probability, **{**KELLY, **overrides})


probabilities = st.floats(min_value=0.0, max_value=1.0)


@settings(max_examples=300, deadline=None)
@given(
    probability=probabilities,
    payoff_ratio=st.floats(min_value=0.01, max_value=100),
    fraction=st.floats(min_value=0.01, max_value=1.0),
    cap=st.floats(min_value=0.001, max_value=1.0),
)
def test_kelly_is_never_negative_and_never_above_cap(
    probability: float, payoff_ratio: float, fraction: float, cap: float
) -> None:
    size = capped_kelly(probability, payoff_ratio=payoff_ratio, fraction=fraction, cap=cap)
    assert 0.0 <= size <= cap


@settings(max_examples=300, deadline=None)
@given(low=probabilities, high=probabilities)
def test_kelly_grows_with_probability(low: float, high: float) -> None:
    low, high = sorted((low, high))
    assert capped_kelly(high, **KELLY) >= capped_kelly(low, **KELLY)
