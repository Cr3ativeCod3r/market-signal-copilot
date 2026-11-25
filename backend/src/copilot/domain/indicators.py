"""Technical indicators over one symbol's daily bars. Pure functions, no I/O.

Two rules keep these safe to use point-in-time:

1. **Causal.** The value on session t uses bars up to and including t,
   never later ones. A property test checks that appending future bars
   leaves every earlier value unchanged.
2. **Fixed windows only.** Every indicator depends on a bounded window
   (at most ``LOOKBACK_SESSIONS`` bars). Recursive smoothers such as
   Wilder's RSI/ATR or an EMA depend on where the history *starts*, so a
   live run reading 1 year and a rebuild reading 20 years would disagree.
   We use the simple-moving-average variants (Cutler's RSI, SMA of true
   range) so the same session always yields the same number.

Returns use adjusted closes (splits and dividends). High and low are
scaled by the same adjustment factor so ranges stay comparable across a
split.
"""

import numpy as np
import pandas as pd

TRADING_DAYS = 252
RSI_WINDOW = 14
ATR_WINDOW = 14
VOL_WINDOW = 21
MA_FAST, MA_SLOW = 50, 200
MOMENTUM_SKIP, MOMENTUM_WINDOW = 21, 252
LOOKBACK_SESSIONS = MOMENTUM_WINDOW + 1
"""Bars needed before a session for every indicator to be defined."""


def _log(values: pd.Series) -> pd.Series:
    return pd.Series(np.log(values.to_numpy(dtype=float)), index=values.index)


def adjusted(bars: pd.DataFrame) -> pd.DataFrame:
    """High, low and close on the adjusted-close scale.

    ``bars`` has columns high, low, close, adj_close (adj_close may be NaN,
    then the raw close is used).
    """
    adj_close = bars["adj_close"].fillna(bars["close"])
    factor = adj_close / bars["close"]
    return pd.DataFrame(
        {"high": bars["high"] * factor, "low": bars["low"] * factor, "close": adj_close}
    )


def log_return(close: pd.Series, sessions: int) -> pd.Series:
    """ln(close_t / close_{t-n})."""
    return _log(close / close.shift(sessions))


def momentum(
    close: pd.Series, window: int = MOMENTUM_WINDOW, skip: int = MOMENTUM_SKIP
) -> pd.Series:
    """Return from t-window to t-skip ("12-1 momentum"): skips the last month's reversal."""
    return _log(close.shift(skip) / close.shift(window))


def rsi(close: pd.Series, window: int = RSI_WINDOW) -> pd.Series:
    """Cutler's RSI in [0, 100]: average gain share over the window. 50 when flat."""
    change = close.diff()
    gain = change.clip(lower=0).rolling(window).mean()
    loss = (-change).clip(lower=0).rolling(window).mean()
    total = gain + loss
    value = 100 * gain / total.where(total > 0)
    return value.where(total > 0, 50.0).where(total.notna())


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    previous = close.shift(1)
    ranges = pd.concat([high - low, (high - previous).abs(), (low - previous).abs()], axis=1)
    return ranges.max(axis=1, skipna=False).where(previous.notna())


def atr_pct(
    high: pd.Series, low: pd.Series, close: pd.Series, window: int = ATR_WINDOW
) -> pd.Series:
    """Average true range over ``window`` sessions as a fraction of the close."""
    return true_range(high, low, close).rolling(window).mean() / close


def ma_cross(close: pd.Series, fast: int = MA_FAST, slow: int = MA_SLOW) -> pd.Series:
    """SMA(fast) / SMA(slow) - 1. Positive in an uptrend ("golden cross" side)."""
    return close.rolling(fast).mean() / close.rolling(slow).mean() - 1


def realized_vol(close: pd.Series, window: int = VOL_WINDOW) -> pd.Series:
    """Annualized standard deviation of daily log returns over ``window`` sessions."""
    daily = _log(close / close.shift(1))
    vol: pd.Series = daily.rolling(window).std(ddof=1) * np.sqrt(TRADING_DAYS)
    return vol


def technical_features(bars: pd.DataFrame) -> pd.DataFrame:
    """All indicators for one symbol. ``bars`` is sorted by session, one row each.

    Returns a frame on the same index. Sessions without enough history are NaN.
    """
    adj = adjusted(bars)
    close = adj["close"]
    return pd.DataFrame(
        {
            "ret_1d": log_return(close, 1),
            "ret_5d": log_return(close, 5),
            "ret_21d": log_return(close, 21),
            "mom_12_1": momentum(close),
            "rsi_14": rsi(close),
            "atr_14_pct": atr_pct(adj["high"], adj["low"], close),
            "ma_cross_50_200": ma_cross(close),
            "vol_21d": realized_vol(close),
        },
        index=bars.index,
    )
