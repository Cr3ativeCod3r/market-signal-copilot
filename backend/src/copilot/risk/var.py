"""Historical Value at Risk and Conditional VaR (expected shortfall).

Both answer "how bad is a bad day?" from the stock's own past returns,
with no distributional assumption:

- **VaR** at confidence c is the loss that was exceeded on only (1 - c)
  of past days. At 95%, one day in twenty was worse.
- **CVaR** is the average loss on those worst days. VaR says where the
  tail starts; CVaR says how deep it goes, which matters more when
  returns have fat tails, as stock returns do.

Losses are reported as positive fractions of position value (0.03 = a
3% loss). A negative VaR means even the bad days were gains, which can
happen on short, trending samples; it is returned as is rather than
clipped, so the numbers stay honest.

Historical VaR is only as good as its window: it can't see a crash that
isn't in the sample. That is why the pipeline reports CVaR next to it
and why sizing uses the volatility forecast, not VaR.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class TailRisk:
    """One-period tail risk of a return series."""

    confidence: float
    var: float
    """Loss exceeded on (1 - confidence) of observations, as a positive fraction."""
    cvar: float
    """Mean loss over the observations at or beyond VaR. Always >= var."""
    observations: int


def historical_tail_risk(
    returns: Sequence[float] | np.ndarray,
    confidence: float,
    min_observations: int,
) -> TailRisk | None:
    """Historical VaR and CVaR of simple returns.

    Args:
        returns: per-period simple returns. NaNs (sessions without a price)
            are dropped.
        confidence: in (0, 1), e.g. 0.95 or 0.99.
        min_observations: below this many valid returns there is no
            estimate: a 99% VaR from 50 days is a guess, not a measurement.

    Returns:
        The estimate, or ``None`` when the history is too short.

    Raises:
        ValueError: ``confidence`` outside (0, 1) or ``min_observations`` < 1.
    """
    if not 0 < confidence < 1:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}")
    if min_observations < 1:
        raise ValueError(f"min_observations must be >= 1, got {min_observations}")
    values = np.asarray(returns, dtype=float)
    losses = -values[~np.isnan(values)]
    if losses.size < min_observations:
        return None
    ordered = np.sort(losses)
    position = confidence * (ordered.size - 1)
    var = float(np.quantile(ordered, confidence, method="linear"))
    # The tail is chosen by rank, not by comparing with the interpolated VaR:
    # a float comparison would let rounding move tied values in or out, so
    # shifting or scaling every return could change which days count.
    cvar = float(ordered[math.ceil(position) :].mean())
    return TailRisk(confidence=confidence, var=var, cvar=cvar, observations=int(losses.size))
