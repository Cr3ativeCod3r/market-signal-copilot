"""Transaction costs and slippage, charged on every unit of turnover.

Large-cap US stocks trade commission-free at most brokers, but crossing
the bid-ask spread and moving the price still cost money. The defaults
are deliberately pessimistic for S&P 500 names (about 1 bp half-spread
in practice for the largest, more for smaller ones): a strategy that
only works with zero costs doesn't work.
"""

from dataclasses import dataclass

import pandas as pd

BPS = 1e-4


@dataclass(frozen=True, slots=True)
class CostModel:
    commission_bps: float = 0.0
    half_spread_bps: float = 2.0
    slippage_bps: float = 3.0
    """Market impact and adverse fills beyond the quoted spread."""

    @property
    def per_unit(self) -> float:
        """Cost of trading 100% of the portfolio value once, as a fraction."""
        return (self.commission_bps + self.half_spread_bps + self.slippage_bps) * BPS


def trading_costs(turnover: pd.Series, model: CostModel) -> pd.Series:
    """Cost of the trades placed at each close, booked on the session they're paid.

    Trades placed at the close of T are paid out of T's portfolio value,
    so they reduce the return booked on T.
    """
    if model.per_unit < 0:
        raise ValueError("costs can't be negative")
    costs: pd.Series = turnover * model.per_unit
    return costs


def net_returns(gross: pd.Series, turnover: pd.Series, model: CostModel) -> pd.Series:
    net: pd.Series = gross - trading_costs(turnover, model)
    return net
