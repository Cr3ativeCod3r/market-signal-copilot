"""Vectorized backtest core: target weights in, daily portfolio returns out.

Timing is the whole point. Weights are decided at the close of session T
from information available then, and earn the return from T's close to
T+1's close. The engine applies that one-session shift itself, so a
caller can't accidentally trade on the same close it observed.

Simplifications, stated so nobody mistakes them for features:
- trades happen at the close (no intraday fills);
- turnover is |w_T - w_{T-1}|, ignoring the drift of weights between
  rebalances, which slightly understates it on volatile days;
- a held stock with no price on a session (halted, delisted) earns 0.
"""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class BacktestPath:
    gross: pd.Series
    """Daily portfolio return before costs, indexed by the session it was earned on."""
    turnover: pd.Series
    """Sum of absolute weight changes traded at each session's close."""


def daily_returns(closes: pd.DataFrame) -> pd.DataFrame:
    """Close-to-close simple returns, labelled by the session they end on."""
    result: pd.DataFrame = closes.pct_change(fill_method=None)
    return result


def simulate(weights: pd.DataFrame, returns: pd.DataFrame) -> BacktestPath:
    """Run target ``weights`` (sessions x symbols, decided at each close) over ``returns``.

    Sessions where no weights were given hold nothing.
    """
    sessions = returns.index
    aligned = weights.reindex(index=sessions, columns=returns.columns).fillna(0.0)
    held = aligned.shift(1).fillna(0.0)  # decided at T, earns T -> T+1
    gross = (held * returns.fillna(0.0)).sum(axis=1)
    turnover = aligned.diff().abs().sum(axis=1)
    turnover.iloc[0] = aligned.iloc[0].abs().sum()
    return BacktestPath(gross=gross, turnover=turnover)
