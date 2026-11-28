import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.risk.stops import Stop, atr_stop, drawdown_at_stop


def test_known_value() -> None:
    stop = atr_stop(100.0, 0.02, multiple=2.5)
    assert stop is not None
    assert stop.distance == pytest.approx(0.05)
    assert stop.price == pytest.approx(95.0)


def test_drawdown_known_value() -> None:
    # 8% of capital in the stock, stop 5% below: 0.4% of the portfolio.
    assert drawdown_at_stop(0.08, Stop(price=95.0, distance=0.05)) == pytest.approx(0.004)
    assert drawdown_at_stop(0.0, Stop(price=95.0, distance=0.05)) == 0.0


@pytest.mark.parametrize("atr_pct", [None, math.nan, 0.0, -0.01, math.inf])
def test_missing_atr_means_no_stop(atr_pct: float | None) -> None:
    assert atr_stop(100.0, atr_pct, multiple=2.0) is None


def test_stop_at_or_below_zero_is_not_a_stop() -> None:
    assert atr_stop(100.0, 0.5, multiple=2.0) is None
    assert atr_stop(100.0, 0.6, multiple=2.0) is None


@pytest.mark.parametrize(("entry", "multiple"), [(0.0, 2.0), (-1.0, 2.0), (100.0, 0.0)])
def test_rejects_invalid_arguments(entry: float, multiple: float) -> None:
    with pytest.raises(ValueError, match=r"entry_price|multiple"):
        atr_stop(entry, 0.02, multiple=multiple)


def test_drawdown_rejects_negative_weight() -> None:
    with pytest.raises(ValueError, match="weight"):
        drawdown_at_stop(-0.1, Stop(price=95.0, distance=0.05))


@settings(max_examples=300, deadline=None)
@given(
    entry=st.floats(min_value=0.01, max_value=1e5),
    atr_pct=st.floats(min_value=1e-4, max_value=0.5),
    multiple=st.floats(min_value=0.1, max_value=5.0),
)
def test_stop_sits_between_zero_and_entry(entry: float, atr_pct: float, multiple: float) -> None:
    stop = atr_stop(entry, atr_pct, multiple=multiple)
    if stop is not None:
        assert 0 < stop.price < entry
        assert 0 < stop.distance < 1
