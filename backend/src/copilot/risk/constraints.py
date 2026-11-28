"""Portfolio constraints applied after each position is sized on its own.

Sizing one stock at a time can still build a bad portfolio: ten
volatility-targeted positions that are all banks are one bet on banks.
Three limits are enforced, in this order:

1. **Position cap.** Each weight is clipped to [0, max_weight]. NaN and
   negative weights become 0 (the project is long-only), and so does an
   infinite one, which can only come from a bug upstream.
2. **Sector cap.** A sector whose total exceeds max_sector is scaled
   down proportionally. Stocks with no known sector (some former index
   members) share one "unknown" bucket, which is capped like any other
   sector rather than left unconstrained.
3. **Gross cap.** If the total exceeds max_gross (1.0 = fully invested,
   no leverage), every weight is scaled down proportionally.

Every step only scales weights down, so a later step can't break an
earlier one. What is cut stays in cash; it is not handed to other
stocks, which would need an optimizer and could push them past their
own risk-based size.
"""

import math
from collections import defaultdict
from collections.abc import Mapping

UNKNOWN_SECTOR = "unknown"


def apply_constraints(
    weights: Mapping[str, float],
    sectors: Mapping[str, str | None],
    *,
    max_weight: float,
    max_sector: float,
    max_gross: float,
) -> dict[str, float]:
    """Constrained long-only weights.

    Args:
        weights: proposed weight per symbol, as fractions of capital.
        sectors: sector per symbol. Missing or ``None`` means unknown.
        max_weight: cap per position, > 0.
        max_sector: cap per sector, > 0.
        max_gross: cap on the sum of all weights, > 0.

    Returns:
        A weight for every input symbol, each in [0, max_weight], with
        every sector total <= max_sector and the sum <= max_gross (up to
        float rounding, ~1e-15).

    Raises:
        ValueError: a non-positive limit.
    """
    for name, value in (
        ("max_weight", max_weight),
        ("max_sector", max_sector),
        ("max_gross", max_gross),
    ):
        if not value > 0:
            raise ValueError(f"{name} must be positive, got {value}")

    clipped = {
        symbol: min(weight, max_weight) if math.isfinite(weight) and weight > 0 else 0.0
        for symbol, weight in weights.items()
    }

    by_sector: dict[str, list[str]] = defaultdict(list)
    for symbol in clipped:
        by_sector[sectors.get(symbol) or UNKNOWN_SECTOR].append(symbol)
    for members in by_sector.values():
        total = math.fsum(clipped[s] for s in members)
        if total > max_sector:
            scale = max_sector / total
            for symbol in members:
                clipped[symbol] *= scale

    gross = math.fsum(clipped.values())
    if gross > max_gross:
        scale = max_gross / gross
        clipped = {symbol: weight * scale for symbol, weight in clipped.items()}
    return clipped
