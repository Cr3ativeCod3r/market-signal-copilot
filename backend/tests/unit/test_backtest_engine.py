import pandas as pd
import pytest

from copilot.backtest.engine import daily_returns, simulate

CLOSES = pd.DataFrame(
    {"A": [100.0, 110.0, 99.0, 99.0], "B": [50.0, 50.0, 55.0, 44.0]},
    index=pd.Index(["d0", "d1", "d2", "d3"]),
)


def test_matches_hand_computed_example() -> None:
    weights = pd.DataFrame(
        {"A": [1.0, 0.5, 0.0, 0.0], "B": [0.0, 0.5, 1.0, 1.0]}, index=CLOSES.index
    )

    path = simulate(weights, daily_returns(CLOSES))

    # d1: held A (decided d0) +10%.  d2: half A -10%, half B +10% = 0.
    # d3: held B (decided d2) -20%.
    assert path.gross.tolist() == pytest.approx([0.0, 0.10, 0.0, -0.20])
    # trades: buy A (1), A->half/half (1), half A -> B (1), hold (0)
    assert path.turnover.tolist() == pytest.approx([1.0, 1.0, 1.0, 0.0])


def test_weights_decided_at_a_close_never_earn_that_same_close() -> None:
    only_on_d1 = pd.DataFrame({"A": [0.0, 1.0, 0.0, 0.0]}, index=CLOSES.index)
    path = simulate(only_on_d1, daily_returns(CLOSES))
    assert path.gross["d1"] == 0  # the +10% of d1 happened before the decision
    assert path.gross["d2"] == pytest.approx(-0.10)


def test_missing_price_while_held_earns_zero() -> None:
    closes = CLOSES.copy()
    closes.loc["d2", "A"] = float("nan")  # halted
    weights = pd.DataFrame({"A": [1.0] * 4}, index=CLOSES.index)
    assert simulate(weights, daily_returns(closes)).gross["d2"] == 0
