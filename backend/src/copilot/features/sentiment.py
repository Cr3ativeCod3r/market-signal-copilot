"""Daily news sentiment per ticker, point-in-time (DDIA ch. 12).

The value for a session is computed at that session's close from articles
that were both *published* and *known to us* by then. Weights decay with
article age (half-life), so yesterday's headline counts less than
today's. An article we fetched late (a straggler) can never leak into an
earlier day: it only affects days whose cutoff is after its ``known_at``.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class ScoredArticle:
    published_at: datetime
    known_at: datetime
    score: float
    """Signed sentiment in [-1, 1]."""


@dataclass(frozen=True, slots=True)
class DailySentiment:
    score: float
    """Decay-weighted mean sentiment, 0.0 when there is no news."""
    articles: int


def sentiment_as_of(
    articles: Iterable[ScoredArticle],
    cutoff: datetime,
    *,
    known_by: datetime | None = None,
    half_life: timedelta = timedelta(days=1),
    lookback: timedelta = timedelta(days=7),
) -> DailySentiment:
    """Sentiment at ``cutoff`` from articles published by then and known by ``known_by``.

    ``known_by`` defaults to ``cutoff`` (strictly what we knew at the close).
    A later ``known_by`` describes a recomputation: articles published
    before the close but fetched afterwards (stragglers) are then included.
    """
    known_by = cutoff if known_by is None else known_by
    weighted = total_weight = 0.0
    count = 0
    for article in articles:
        if article.known_at > known_by or article.published_at > cutoff:
            continue
        age = cutoff - article.published_at
        if age > lookback:
            continue
        weight = math.exp(-math.log(2) * age / half_life)
        weighted += weight * article.score
        total_weight += weight
        count += 1
    return DailySentiment(weighted / total_weight if total_weight else 0.0, count)
