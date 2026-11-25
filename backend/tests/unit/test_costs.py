import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from copilot.backtest.costs import CostModel, net_returns, trading_costs


def test_known_cost() -> None:
    model = CostModel(commission_bps=1, half_spread_bps=2, slippage_bps=3)
    turnover = pd.Series([2.0, 0.5, 0.0])

    assert model.per_unit == pytest.approx(0.0006)
    assert trading_costs(turnover, model).tolist() == pytest.approx([0.0012, 0.0003, 0.0])


def test_holding_still_costs_nothing() -> None:
    gross = pd.Series([0.01, -0.02])
    assert net_returns(gross, pd.Series([0.0, 0.0]), CostModel()).equals(gross)


def test_negative_costs_are_refused() -> None:
    with pytest.raises(ValueError, match="negative"):
        trading_costs(pd.Series([1.0]), CostModel(commission_bps=-10))


@given(
    gross=st.lists(st.floats(-0.2, 0.2), min_size=1, max_size=50),
    bps=st.floats(0, 50),
    seed=st.integers(0, 100),
)
def test_costs_never_increase_returns_and_grow_with_trading(
    gross: list[float], bps: float, seed: int
) -> None:
    g = pd.Series(gross)
    turnover = pd.Series([(seed + i) % 3 * 0.5 for i in range(len(gross))])
    cheap = net_returns(g, turnover, CostModel(slippage_bps=bps))
    dear = net_returns(g, turnover, CostModel(slippage_bps=bps + 10))

    assert (cheap <= g + 1e-15).all()
    assert (dear <= cheap + 1e-15).all()
