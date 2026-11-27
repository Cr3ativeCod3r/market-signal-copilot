import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain.indicators import (
    LOOKBACK_SESSIONS,
    adjusted,
    atr_pct,
    beta_and_idio_vol,
    high_distance,
    log_return,
    ma_cross,
    momentum,
    realized_vol,
    rsi,
    technical_features,
    true_range,
    volume_ratio,
)


def bars_from_closes(closes: list[float], spread: float = 0.01) -> pd.DataFrame:
    close = pd.Series(closes, dtype=float)
    return pd.DataFrame(
        {
            "open": close,
            "high": close * (1 + spread),
            "low": close * (1 - spread),
            "close": close,
            "adj_close": close,
            "volume": 1_000,
        }
    )


def test_log_return_known_value() -> None:
    close = pd.Series([100.0, 110.0, 121.0])
    assert log_return(close, 2).iloc[2] == pytest.approx(math.log(1.21))
    assert log_return(close, 2).iloc[:2].isna().all()


def test_momentum_skips_the_last_month() -> None:
    close = pd.Series(np.arange(1, 301, dtype=float))
    value = momentum(close, window=252, skip=21).iloc[-1]
    assert value == pytest.approx(math.log(close.iloc[-22] / close.iloc[-253]))


def test_rsi_extremes_and_flat() -> None:
    up = pd.Series(np.arange(1, 30, dtype=float))
    assert rsi(up).iloc[-1] == 100
    assert rsi(up[::-1].reset_index(drop=True)).iloc[-1] == 0
    assert rsi(pd.Series([5.0] * 30)).iloc[-1] == 50
    assert rsi(up).iloc[:14].isna().all()


def test_rsi_known_value() -> None:
    # 7 gains of +2 and 7 losses of -1 in the window: 14 / (14 + 7) = 2/3
    steps = [2.0, -1.0] * 7
    close = pd.Series(np.cumsum([100.0, *steps]))
    assert rsi(close).iloc[-1] == pytest.approx(100 * 2 / 3)


def test_true_range_uses_previous_close_gaps() -> None:
    high = pd.Series([10.0, 12.0])
    low = pd.Series([9.0, 11.0])
    close = pd.Series([9.5, 11.5])
    # gap up: |12 - 9.5| = 2.5 beats high - low = 1
    assert true_range(high, low, close).tolist()[1] == 2.5


def test_atr_pct_known_value() -> None:
    bars = bars_from_closes([100.0] * 20, spread=0.01)  # constant range of 2.0
    assert atr_pct(bars["high"], bars["low"], bars["close"]).iloc[-1] == pytest.approx(0.02)


def test_ma_cross_sign_follows_trend() -> None:
    assert ma_cross(pd.Series(np.linspace(10, 50, 250))).iloc[-1] > 0
    assert ma_cross(pd.Series(np.linspace(50, 10, 250))).iloc[-1] < 0


def test_realized_vol_zero_for_constant_growth() -> None:
    close = pd.Series(100 * 1.01 ** np.arange(40))
    assert realized_vol(close).iloc[-1] == pytest.approx(0, abs=1e-12)


def test_split_does_not_show_up_as_a_crash() -> None:
    bars = bars_from_closes([100.0] * 30)
    bars.loc[15:, ["open", "high", "low", "close"]] /= 2  # 2:1 split, raw prices halve
    adj = adjusted(bars)
    assert adj["close"].nunique() == 1
    assert technical_features(bars)["ret_1d"].iloc[15] == 0


def test_every_indicator_is_defined_after_the_lookback() -> None:
    closes = list(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, 300))))
    market = pd.Series(np.linspace(100, 120, 300) + np.sin(range(300)))
    features = technical_features(bars_from_closes(closes), market)
    assert features.iloc[LOOKBACK_SESSIONS - 1 :].notna().all().all()
    assert technical_features(bars_from_closes(closes))["beta_63"].isna().all()  # no market
    assert features.iloc[LOOKBACK_SESSIONS - 2].isna().any()


prices = st.lists(st.floats(1, 1_000, allow_nan=False), min_size=2, max_size=320)


@settings(max_examples=60, deadline=None)
@given(closes=prices, cut=st.integers(1, 319))
def test_indicators_are_causal(closes: list[float], cut: int) -> None:
    """Appending future bars never changes an earlier value (no look-ahead)."""
    cut = min(cut, len(closes))
    full = technical_features(bars_from_closes(closes))
    prefix = technical_features(bars_from_closes(closes[:cut]))
    pd.testing.assert_frame_equal(full.iloc[:cut], prefix)


@settings(max_examples=60, deadline=None)
@given(closes=prices)
def test_indicator_bounds(closes: list[float]) -> None:
    features = technical_features(bars_from_closes(closes))
    assert features["rsi_14"].dropna().between(0, 100).all()
    assert (features["atr_14_pct"].dropna() >= 0).all()
    assert (features["vol_21d"].dropna() >= 0).all()


def test_high_distance_known_values() -> None:
    close = pd.Series([10.0, 20.0, 15.0, 20.0])
    assert high_distance(close, window=3).tolist()[2:] == [-0.25, 0.0]


def test_volume_ratio_detects_rising_attention() -> None:
    volume = pd.Series([100.0] * 63 + [300.0] * 21)
    assert volume_ratio(volume).iloc[-1] == pytest.approx(300 / ((42 * 100 + 21 * 300) / 63))


def test_beta_and_idio_vol_on_a_leveraged_copy_of_the_market() -> None:
    rng = np.random.default_rng(4)
    market = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, 100)))
    stock = pd.Series(100 * np.cumprod(1 + 2 * market.pct_change().fillna(0)))

    beta, idio = beta_and_idio_vol(stock, market)

    assert beta.iloc[-1] == pytest.approx(2.0)
    assert idio.iloc[-1] == pytest.approx(0.0, abs=1e-6)
    assert beta.iloc[:63].isna().all()


@settings(max_examples=40, deadline=None)
@given(closes=prices, cut=st.integers(1, 319))
def test_market_relative_indicators_are_causal(closes: list[float], cut: int) -> None:
    cut = min(cut, len(closes))
    market = pd.Series(np.linspace(100, 130, len(closes)) * (1 + 0.01 * np.sin(range(len(closes)))))
    full = technical_features(bars_from_closes(closes), market)
    prefix = technical_features(bars_from_closes(closes[:cut]), market.iloc[:cut])
    pd.testing.assert_frame_equal(full.iloc[:cut], prefix)
