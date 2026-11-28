"""ATR-based stop-loss levels and the drawdown a stop implies.

A stop set a fixed percentage below the entry is too tight for a
volatile stock (normal noise triggers it) and too loose for a calm one.
Setting it a multiple of the average true range (ATR) below the entry
scales it to how much the stock usually moves in a day.

The drawdown at the stop is the share of the whole portfolio lost if
the stop is hit: position weight times the distance to the stop. It is
a planning number, not a guarantee: a stock that gaps through the stop
overnight fills lower, so the realized loss can be larger. The UI shows
it next to CVaR, which does include past gaps.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Stop:
    """A stop-loss level for a long position."""

    price: float
    distance: float
    """Distance below the entry as a fraction of the entry price, in (0, 1)."""


def atr_stop(entry_price: float, atr_pct: float | None, *, multiple: float) -> Stop | None:
    """Stop ``multiple`` ATRs below the entry of a long position.

    Args:
        entry_price: the reference price (the last close), > 0.
        atr_pct: average true range as a fraction of the close, as in the
            ``atr_14_pct`` feature. ``None`` or NaN when not computable.
        multiple: how many ATRs below the entry, > 0. 2 to 3 is common.

    Returns:
        The stop, or ``None`` when ATR is missing or so large that the
        stop would sit at or below zero: then no ATR stop is meaningful.

    Raises:
        ValueError: a non-positive ``entry_price`` or ``multiple``.
    """
    if not entry_price > 0:
        raise ValueError(f"entry_price must be positive, got {entry_price}")
    if not multiple > 0:
        raise ValueError(f"multiple must be positive, got {multiple}")
    if atr_pct is None or not math.isfinite(atr_pct) or atr_pct <= 0:
        return None
    distance = multiple * atr_pct
    if distance >= 1:
        return None
    return Stop(price=entry_price * (1 - distance), distance=distance)


def drawdown_at_stop(weight: float, stop: Stop) -> float:
    """Fraction of the portfolio lost if the position is stopped out at its level.

    Args:
        weight: position weight as a fraction of capital, >= 0.
        stop: the position's stop.

    Raises:
        ValueError: a negative ``weight``.
    """
    if not weight >= 0:
        raise ValueError(f"weight must be non-negative, got {weight}")
    return weight * stop.distance
