from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from copilot.features.sentiment import DailySentiment, ScoredArticle, sentiment_as_of

CLOSE = datetime(2025, 3, 4, 21, tzinfo=UTC)
hours = st.integers(-10 * 24, 10 * 24).map(lambda h: CLOSE + timedelta(hours=h))
articles = st.lists(
    st.builds(ScoredArticle, published_at=hours, known_at=hours, score=st.floats(-1, 1)),
    max_size=30,
)


@given(known=articles, late=articles)
def test_late_news_never_changes_an_earlier_day(
    known: list[ScoredArticle], late: list[ScoredArticle]
) -> None:
    stragglers = [a for a in late if a.known_at > CLOSE]

    assert sentiment_as_of(known + stragglers, CLOSE) == sentiment_as_of(known, CLOSE)


@given(items=articles)
def test_score_stays_in_range(items: list[ScoredArticle]) -> None:
    assert -1 <= sentiment_as_of(items, CLOSE).score <= 1


def test_recent_news_weighs_more() -> None:
    fresh = ScoredArticle(CLOSE - timedelta(hours=1), CLOSE - timedelta(hours=1), 1.0)
    old = ScoredArticle(CLOSE - timedelta(days=3), CLOSE - timedelta(days=3), -1.0)

    result = sentiment_as_of([fresh, old], CLOSE)

    assert result.articles == 2
    assert result.score == pytest.approx(0.78, abs=0.01)  # weights ~0.97 vs ~0.125


def test_no_news_is_neutral() -> None:
    assert sentiment_as_of([], CLOSE) == DailySentiment(0.0, 0)
