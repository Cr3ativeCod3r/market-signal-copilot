"""Assemble one feature row per (symbol, session), point-in-time. Pure, no I/O.

A row for session T uses facts whose *event time* is at or before the
close of T (bars up to T, news published by the close, macro vintages
public by the close) and that we *knew* by the knowledge cutoff K, the
moment the pipeline reads its inputs. The readers apply the K filter in
SQL, and this module applies the event-time cutoff per session.

``build_rows`` is the specification that the property tests exercise:
appending facts learned after K, or facts about events after T, must not
change the row for T.

Straggler events (DDIA ch. 12): when a source hasn't caught up with T by
K, the row is still produced from the newest facts available, but it
names the lagging sources in ``missing``. A later run that sees the late
data writes a corrected version of the row; the first one is kept.
"""

import bisect
import hashlib
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd

from copilot.domain.indicators import technical_features
from copilot.domain.macro import FED_FUNDS, TERM_SPREAD, VIX, MacroRegime
from copilot.features.sentiment import ScoredArticle, sentiment_as_of

FEATURE_SET_VERSION = "v2"
PIPELINE_VERSION = "features@2"
SENTIMENT_LOOKBACK = timedelta(days=7)
STALE_PRICE_LIMIT = timedelta(days=7)
"""A row is produced from the latest bar up to this old, flagged ``prices``."""
STALE_MACRO_LIMIT = timedelta(days=10)
REQUIRED_MACRO = (VIX, TERM_SPREAD, FED_FUNDS)
SIGNIFICANT_DIGITS = 10
"""Stored values are rounded so float noise never looks like a data change."""

FeatureValues = dict[str, float | None]


@dataclass(frozen=True, slots=True)
class FeatureRow:
    symbol: str
    as_of_date: date
    values: FeatureValues
    missing: tuple[str, ...] = ()
    """Sources that hadn't caught up with the session by the knowledge cutoff."""


def clean(value: float | None) -> float | None:
    """NaN/inf → None, finite values rounded to ``SIGNIFICANT_DIGITS``."""
    if value is None or not math.isfinite(value):
        return None
    return float(f"{value:.{SIGNIFICANT_DIGITS}g}")


class _Articles:
    """Articles sorted by publication time, for fast lookback windows."""

    def __init__(self, articles: Iterable[ScoredArticle]) -> None:
        self._items = sorted(articles, key=lambda a: a.published_at)
        self._times = [a.published_at for a in self._items]

    def window(self, cutoff: datetime) -> list[ScoredArticle]:
        lo = bisect.bisect_left(self._times, cutoff - SENTIMENT_LOOKBACK)
        hi = bisect.bisect_right(self._times, cutoff)
        return self._items[lo:hi]


def build_rows(
    symbol: str,
    bars: pd.DataFrame,
    sessions: Mapping[date, datetime],
    articles: Iterable[ScoredArticle],
    regimes: Mapping[date, MacroRegime],
    known_by: datetime,
    news_watermark: datetime | None = None,
    market: pd.Series | None = None,
) -> list[FeatureRow]:
    """Feature rows for ``symbol`` on each session with a bar at most a week old.

    Args:
        bars: the symbol's daily bars as known at ``known_by`` (columns bar_date,
            open, high, low, close, adj_close, volume), any order.
        sessions: session date → its close (UTC), the event-time cutoff.
        articles: scored articles mentioning the symbol.
        regimes: macro regime per session, already point-in-time.
        known_by: the knowledge cutoff K.
        news_watermark: newest ``known_at`` of scored news at K. News for a
            session is complete once a fetch has run after its close.
        market: the benchmark's adjusted close by session date (for beta and
            idiosyncratic volatility).
    """
    if bars.empty:
        return []
    ordered = bars.sort_values("bar_date").reset_index(drop=True)
    aligned = market.reindex(list(ordered["bar_date"])) if market is not None else None
    technical = technical_features(ordered, aligned)
    technical.index = pd.Index(ordered["bar_date"])
    by_day: dict[date, dict[str, float]] = technical.to_dict("index")  # type: ignore[assignment]
    bar_days = list(by_day)
    news = _Articles(articles)

    rows: list[FeatureRow] = []
    for day, close in sessions.items():
        index = bisect.bisect_right(bar_days, day)
        if index == 0 or day - bar_days[index - 1] > STALE_PRICE_LIMIT:
            continue
        latest_bar = bar_days[index - 1]
        values: FeatureValues = {k: clean(v) for k, v in by_day[latest_bar].items()}
        sentiment = sentiment_as_of(news.window(close), close, known_by=known_by)
        values["sentiment"] = clean(sentiment.score)
        values["news_count"] = float(sentiment.articles)
        regime = regimes.get(day)
        values |= {k: clean(v) for k, v in (regime.as_features() if regime else {}).items()}
        missing = (
            ("macro",) * _macro_lagging(regime, day)
            + ("news",) * (news_watermark is None or news_watermark < close)
            + ("prices",) * (latest_bar < day)
        )
        rows.append(FeatureRow(symbol, day, values, missing))
    return rows


def _macro_lagging(regime: MacroRegime | None, day: date) -> bool:
    if regime is None:
        return True
    return any(
        series not in regime.latest or day - regime.latest[series] > STALE_MACRO_LIMIT
        for series in REQUIRED_MACRO
    )


def input_snapshot_id(
    bars: pd.DataFrame, articles: Sequence[ScoredArticle], macro_digest: str
) -> str:
    """Content hash of the raw inputs a run read for one symbol (lineage)."""
    digest = hashlib.sha256()
    digest.update(pd.util.hash_pandas_object(bars, index=False).to_numpy().tobytes())
    for a in sorted(articles, key=lambda a: (a.published_at, a.known_at, a.score)):
        digest.update(f"{a.published_at.isoformat()}|{a.known_at.isoformat()}|{a.score}".encode())
    digest.update(macro_digest.encode())
    return digest.hexdigest()[:16]
