"""Rule-based baseline: 12-1 momentum plus news sentiment, ranked per session.

The baseline exists to be beaten. Any learned model has to do better
than "buy what went up and has good news" after costs, or it isn't worth
its complexity. It is deterministic and needs no training, so it also
serves as the fallback when there isn't enough history to fit a model.

Scores are cross-sectional: each feature is z-scored against the other
stocks on the same session (clipped at ±3), so a market-wide rally
doesn't make every stock look like a buy.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

MODEL_VERSION = "baseline@1"
LONG, NEUTRAL, AVOID = "long", "neutral", "avoid"


@dataclass(frozen=True, slots=True)
class BaselineConfig:
    momentum_weight: float = 0.7
    sentiment_weight: float = 0.3
    threshold: float = 0.5
    """|score| above this gives a long or avoid direction."""
    require_uptrend: bool = True
    """Only go long when the 50-day average is above the 200-day one."""


def cross_sectional_z(frame: pd.DataFrame, column: str) -> pd.Series:
    """Z-score of ``column`` within each session, clipped to ±3. Missing → 0 (no opinion)."""
    grouped = frame.groupby("as_of_date")[column]
    std = grouped.transform("std", ddof=0)
    z = (frame[column] - grouped.transform("mean")) / std.where(std > 0)
    return z.clip(-3, 3).fillna(0.0)


def baseline_signals(features: pd.DataFrame, config: BaselineConfig | None = None) -> pd.DataFrame:
    """Score every (symbol, session) row.

    Args:
        features: columns symbol, as_of_date, mom_12_1, sentiment, ma_cross_50_200.

    Returns:
        symbol, as_of_date, score, direction; sorted by session then symbol.
    """
    config = config or BaselineConfig()
    frame = features.sort_values(["as_of_date", "symbol"]).reset_index(drop=True)
    score = config.momentum_weight * cross_sectional_z(
        frame, "mom_12_1"
    ) + config.sentiment_weight * cross_sectional_z(frame, "sentiment")
    uptrend = frame["ma_cross_50_200"].fillna(0) > 0 if config.require_uptrend else True
    direction = np.select(
        [(score >= config.threshold) & uptrend, score <= -config.threshold],
        [LONG, AVOID],
        default=NEUTRAL,
    )
    return pd.DataFrame(
        {
            "symbol": frame["symbol"],
            "as_of_date": frame["as_of_date"],
            "score": score.round(10),
            "direction": direction,
        }
    )
