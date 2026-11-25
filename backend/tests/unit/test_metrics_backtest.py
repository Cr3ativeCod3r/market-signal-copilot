import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from copilot.backtest.metrics import compute_metrics, max_drawdown


def test_constant_growth_known_values() -> None:
    daily = (1.10) ** (1 / 252) - 1  # exactly +10% a year
    m = compute_metrics(pd.Series([daily] * 504))

    assert m.cagr == pytest.approx(0.10)
    assert m.total_return == pytest.approx(0.21)
    assert m.volatility == pytest.approx(0, abs=1e-12)
    assert (m.sharpe, m.sortino) == (0.0, 0.0)  # no spread: ratio undefined, reported as 0
    assert m.max_drawdown == 0
    assert m.hit_rate == 1


def test_known_series() -> None:
    returns = pd.Series([0.10, -0.20, 0.05, 0.0, 0.10])
    turnover = pd.Series([1.0, 0.0, 0.5, 0.0, 0.5])
    m = compute_metrics(returns, turnover)

    mean, std = returns.mean(), returns.std(ddof=1)
    downside = math.sqrt((0.2**2) / 5)
    assert m.total_return == pytest.approx(1.1 * 0.8 * 1.05 * 1.1 - 1)
    assert m.sharpe == pytest.approx(mean / std * math.sqrt(252))
    assert m.sortino == pytest.approx(mean / downside * math.sqrt(252))
    assert m.max_drawdown == pytest.approx(-0.20)  # from 1.10 down to 0.88
    assert m.hit_rate == pytest.approx(3 / 4)  # the flat day doesn't count
    assert m.avg_turnover == pytest.approx(0.4)


def test_drawdown_from_the_starting_capital() -> None:
    assert max_drawdown(pd.Series([-0.5, 0.2])) == pytest.approx(-0.5)


def test_empty_is_an_error() -> None:
    with pytest.raises(ValueError, match="no returns"):
        compute_metrics(pd.Series([], dtype=float))


@given(st.lists(st.floats(-0.5, 0.5), min_size=2, max_size=300))
def test_invariants(values: list[float]) -> None:
    m = compute_metrics(pd.Series(values))
    assert -1 <= m.max_drawdown <= 0
    assert 0 <= m.hit_rate <= 1
    assert m.volatility >= 0
    assert np.isfinite([m.sharpe, m.sortino, m.cagr]).all()
