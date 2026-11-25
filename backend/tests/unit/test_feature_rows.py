from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain.macro import MacroRegime
from copilot.features.build import FeatureRow, build_rows, clean, input_snapshot_id
from copilot.features.sentiment import ScoredArticle

START = date(2024, 1, 1)
DAYS = [START + timedelta(days=i) for i in range(300)]
CLOSES = {d: datetime(d.year, d.month, d.day, 21, tzinfo=UTC) for d in DAYS}
K = CLOSES[DAYS[-1]] + timedelta(hours=2)
REGIME = MacroRegime(20.0, 0.5, 0.0, -0.25, {})


def make_bars(n: int = 300, seed: int = 3) -> pd.DataFrame:
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.01, n)))
    return pd.DataFrame(
        {
            "bar_date": DAYS[:n],
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "adj_close": close,
            "volume": 1_000,
        }
    )


def rows_for(
    bars: pd.DataFrame, articles: list[ScoredArticle], days: list[date]
) -> list[FeatureRow]:
    sessions = {d: CLOSES[d] for d in days}
    return build_rows("ABC", bars, sessions, articles, dict.fromkeys(days, REGIME), K)


def test_row_combines_technical_sentiment_and_macro() -> None:
    day = DAYS[-1]
    article = ScoredArticle(CLOSES[day] - timedelta(hours=3), CLOSES[day], 0.6)

    [row] = rows_for(make_bars(), [article], [day])

    bars = make_bars()
    expected_ret = np.log(bars["adj_close"].iloc[-1] / bars["adj_close"].iloc[-2])
    assert row.values["ret_1d"] == pytest.approx(expected_ret)
    assert row.values["sentiment"] == pytest.approx(0.6)
    assert row.values["news_count"] == 1
    assert (row.values["vix"], row.values["fed_funds_change_3m"]) == (20.0, -0.25)
    assert row.values["mom_12_1"] is not None  # 300 bars cover the 253-session window


def test_early_sessions_have_missing_indicators_not_nan() -> None:
    [row] = rows_for(make_bars(), [], [DAYS[5]])
    assert row.values["mom_12_1"] is None
    assert row.values["ret_1d"] is not None


def test_no_row_for_a_session_without_a_bar() -> None:
    assert rows_for(make_bars(n=100), [], [DAYS[150]]) == []


def test_clean_rounds_float_noise() -> None:
    assert clean(0.1 + 0.2) == clean(0.3)
    assert clean(float("nan")) is None
    assert clean(float("inf")) is None


def test_input_snapshot_id_tracks_content() -> None:
    bars = make_bars()
    base = input_snapshot_id(bars, [], "m")
    changed = bars.copy()
    changed.loc[10, "close"] *= 1.001
    assert input_snapshot_id(bars.copy(), [], "m") == base
    assert input_snapshot_id(changed, [], "m") != base
    assert input_snapshot_id(bars, [], "other-macro") != base


hours = st.integers(-24 * 30, 24 * 30)


@settings(max_examples=60, deadline=None)
@given(
    published=st.lists(st.tuples(hours, hours, st.floats(-1, 1)), max_size=15),
    late=st.lists(st.tuples(hours, st.integers(1, 24 * 30), st.floats(-1, 1)), max_size=15),
    day_index=st.integers(260, 280),
    extra_bars=st.integers(1, 19),
)
def test_late_or_future_facts_never_change_a_row(
    published: list[tuple[int, int, float]],
    late: list[tuple[int, int, float]],
    day_index: int,
    extra_bars: int,
) -> None:
    """Facts known after K, or about events after T, leave the row for T unchanged."""
    day = DAYS[day_index]
    close = CLOSES[day]
    known = [
        ScoredArticle(close + timedelta(hours=p), min(close + timedelta(hours=k), K), s)
        for p, k, s in published
    ]
    after_k = [
        ScoredArticle(close + timedelta(hours=p), K + timedelta(hours=k), s) for p, k, s in late
    ]
    after_t = [
        ScoredArticle(close + timedelta(hours=k), close + timedelta(hours=k), s) for _, k, s in late
    ]
    bars = make_bars(n=day_index + 1)
    more_bars = make_bars(n=day_index + 1 + extra_bars)

    baseline = rows_for(bars, known, [day])
    assert rows_for(more_bars, known + after_k + after_t, [day]) == baseline


FRESH_REGIME = MacroRegime(
    20.0, 0.5, 0.0, -0.25, {"VIXCLS": DAYS[-2], "T10Y2Y": DAYS[-2], "DFF": DAYS[-2]}
)


def test_complete_row_has_nothing_missing() -> None:
    day = DAYS[-1]
    [row] = build_rows(
        "ABC", make_bars(), {day: CLOSES[day]}, [], {day: FRESH_REGIME}, K, news_watermark=K
    )
    assert row.missing == ()


def test_lagging_sources_are_named() -> None:
    day = DAYS[-1]
    stale = MacroRegime(20.0, 0.5, 0.0, None, {"VIXCLS": DAYS[-2], "T10Y2Y": DAYS[-2]})
    [row] = build_rows(
        "ABC",
        make_bars(n=len(DAYS) - 1),  # today's bar hasn't arrived
        {day: CLOSES[day]},
        [],
        {day: stale},  # Fed funds never published
        K,
        news_watermark=CLOSES[day] - timedelta(hours=1),  # last news fetch before the close
    )
    assert row.missing == ("macro", "news", "prices")
    assert row.values["ret_1d"] is not None  # values from the latest bar we have
