import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.risk.sizing import volatility_target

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
