"""Performance metrics over daily returns. Risk-free rate taken as 0.

Annualization assumes 252 sessions per year. Sharpe and Sortino use the
daily mean and spread scaled by sqrt(252), which is the usual convention
and is stated here because it overstates them slightly for strategies
with autocorrelated returns.
"""

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

TRADING_DAYS = 252


@dataclass(frozen=True, slots=True)
class Metrics:
    total_return: float
    cagr: float
    volatility: float
    sharpe: float
    sortino: float
    max_drawdown: float
    """Largest peak-to-trough fall of the equity curve, as a negative fraction."""
    hit_rate: float
    """Share of sessions with a non-zero return that were positive."""
    avg_turnover: float
    """Mean daily turnover (1.0 = the whole portfolio traded once)."""
    sessions: int

    def as_dict(self, digits: int = 6) -> dict[str, float | int]:
        return {
            k: (round(v, digits) if isinstance(v, float) else v) for k, v in asdict(self).items()
        }


def equity_curve(returns: pd.Series) -> pd.Series:
    curve: pd.Series = (1 + returns).cumprod()
    return curve


def max_drawdown(returns: pd.Series) -> float:
    curve = equity_curve(returns)
    peak = curve.cummax().clip(lower=1.0)  # the curve starts at 1 before the first session
    return float((curve / peak - 1).min()) if len(curve) else 0.0


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator > 1e-12 else 0.0  # flat series: undefined


def compute_metrics(returns: pd.Series, turnover: pd.Series | None = None) -> Metrics:
    r = returns.fillna(0.0).to_numpy(dtype=float)
    n = len(r)
    if n == 0:
        raise ValueError("no returns")
    growth = float(np.prod(1 + r))
    years = n / TRADING_DAYS
    downside = math.sqrt(float(np.mean(np.minimum(r, 0) ** 2)))
    daily_std = float(np.std(r, ddof=1)) if n > 1 else 0.0
    active = r[r != 0]
    return Metrics(
        total_return=growth - 1,
        cagr=growth ** (1 / years) - 1 if growth > 0 else -1.0,
        volatility=daily_std * math.sqrt(TRADING_DAYS),
        sharpe=_ratio(float(np.mean(r)), daily_std) * math.sqrt(TRADING_DAYS),
        sortino=_ratio(float(np.mean(r)), downside) * math.sqrt(TRADING_DAYS),
        max_drawdown=max_drawdown(pd.Series(r)),
        hit_rate=float(np.mean(active > 0)) if len(active) else 0.0,
        avg_turnover=float(turnover.fillna(0).mean()) if turnover is not None else 0.0,
        sessions=n,
    )
