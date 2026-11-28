"""Position sizing by volatility targeting.

The idea: every position should carry roughly the same risk, not the
same dollars. A stock expected to swing 60% a year gets a third of the
weight of one expected to swing 20%. The weight is

    weight = target volatility / forecast volatility, capped at max_weight

The forecast is the ``lgbm-vol@1`` model's 21-session volatility. EWMA
volatility is the fallback when the model has no forecast for a stock
(ADR-020): the two are statistically tied out of sample, so falling
back costs little, and the result records which one was used.
"""

import math
from dataclasses import dataclass
from typing import Literal, TypeGuard

VolSource = Literal["model", "ewma"]


@dataclass(frozen=True, slots=True)
class VolTarget:
    """A volatility-targeted position weight and the forecast behind it."""

    weight: float
    """Fraction of capital, in [0, max_weight]."""
    volatility: float
    """Annualized volatility used, after the floor."""
    source: VolSource


def _usable(value: float | None) -> TypeGuard[float]:
    return value is not None and math.isfinite(value) and value > 0


def volatility_target(
    model_vol: float | None,
    ewma_vol: float | None,
    *,
    target_vol: float,
    max_weight: float,
    vol_floor: float,
) -> VolTarget | None:
    """Weight that gives a position the target annualized volatility.

    Args:
        model_vol: the model's annualized volatility forecast, if any.
        ewma_vol: the EWMA annualized volatility, used when the model
            forecast is missing, NaN or not positive.
        target_vol: annualized volatility each position should carry.
        max_weight: cap on a single position, so a very calm stock can't
            take the whole book.
        vol_floor: forecasts below this are raised to it, so a stale or
            near-zero forecast can't blow the weight up to the cap.

    Returns:
        The target, or ``None`` when neither forecast is usable: no
        forecast means no size, never a guess.

    Raises:
        ValueError: a non-positive ``target_vol``, ``max_weight`` or
            ``vol_floor``.
    """
    for name, value in (
        ("target_vol", target_vol),
        ("max_weight", max_weight),
        ("vol_floor", vol_floor),
    ):
        if not value > 0:
            raise ValueError(f"{name} must be positive, got {value}")
    source: VolSource
    forecast: float
    if _usable(model_vol):
        source, forecast = "model", model_vol
    elif _usable(ewma_vol):
        source, forecast = "ewma", ewma_vol
    else:
        return None
    volatility = max(forecast, vol_floor)
    return VolTarget(
        weight=min(target_vol / volatility, max_weight), volatility=volatility, source=source
    )
