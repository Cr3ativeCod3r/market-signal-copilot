"""Forward-return labels: what the model learns to predict. Pure, no I/O.

The label for session T is the return from T's close to the close h
sessions later. It is the *only* place where future prices may appear,
and it must never be used as an input for T. Training code enforces that
with an embargo (``copilot.ml.walk_forward``): a label isn't known until
T + h, so a model trained on day D may only use labels of sessions up to
D - h.
"""

import numpy as np
import pandas as pd

DEFAULT_HORIZON = 5
"""Sessions ahead: one trading week."""


def wide_closes(prices: pd.DataFrame) -> pd.DataFrame:
    """Long prices (symbol, bar_date, adj_close) → one row per session, one column per symbol."""
    wide = prices.pivot(index="bar_date", columns="symbol", values="adj_close")
    return wide.sort_index().astype(float)


def forward_returns(closes: pd.DataFrame, horizon: int = DEFAULT_HORIZON) -> pd.DataFrame:
    """Simple return from the close of T to the close of T + ``horizon`` sessions.

    Uses exactly two prices per label (T and T + h). The last ``horizon``
    sessions have no label yet (NaN).
    """
    if horizon < 1:
        raise ValueError("horizon must be at least one session")
    result: pd.DataFrame = closes.shift(-horizon) / closes - 1
    return result


def labels(prices: pd.DataFrame, benchmark: str, horizon: int = DEFAULT_HORIZON) -> pd.DataFrame:
    """Per (symbol, session): forward return, excess over the benchmark and a 0/1 target.

    ``target`` is 1 when the stock beats the benchmark over the horizon, NaN
    when either return is unknown. Returns columns symbol, as_of_date,
    fwd_return, fwd_excess, target (benchmark rows excluded).
    """
    closes = wide_closes(prices)
    if benchmark not in closes:
        raise ValueError(f"benchmark {benchmark} has no prices")
    fwd = forward_returns(closes, horizon)
    excess = fwd.sub(fwd[benchmark], axis=0).drop(columns=benchmark)
    fwd = fwd.drop(columns=benchmark)
    out = pd.DataFrame(
        {
            "fwd_return": fwd.stack(future_stack=True),
            "fwd_excess": excess.stack(future_stack=True),
        }
    )
    out["target"] = np.where(out["fwd_excess"].isna(), np.nan, (out["fwd_excess"] > 0) * 1.0)
    out.index.names = ["as_of_date", "symbol"]
    return out.reset_index()[["symbol", "as_of_date", "fwd_return", "fwd_excess", "target"]]


VOL_HORIZON = 21
"""Sessions ahead for volatility forecasts: about one month."""


def forward_volatility(closes: pd.DataFrame, horizon: int = VOL_HORIZON) -> pd.DataFrame:
    """Annualized realized volatility over the next ``horizon`` sessions.

    For session T it uses the daily log returns of T+1 .. T+horizon, i.e. the
    closes of T .. T+horizon and nothing else. The last ``horizon`` sessions
    have no label yet (NaN). A session with any missing close in that span is
    NaN too, rather than a volatility of fewer days.
    """
    if horizon < 2:
        raise ValueError("horizon must be at least two sessions")
    daily = (closes / closes.shift(1)).apply(np.log)
    future = daily.rolling(horizon).std(ddof=1).shift(-horizon)  # std of T+1..T+h, at T
    result: pd.DataFrame = future * np.sqrt(252)
    return result
