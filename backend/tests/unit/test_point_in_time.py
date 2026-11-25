"""Property tests: nothing learned after t can change a result computed for t."""

from datetime import UTC, date, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain.point_in_time import Fact, select_as_of

BASE = datetime(2025, 1, 1, tzinfo=UTC)

facts_strategy = st.lists(
    st.builds(
        Fact,
        key=st.sampled_from(["AAA", "BBB"]),
        event_date=st.integers(0, 20).map(lambda d: date(2025, 1, 1) + timedelta(days=d)),
        known_at=st.integers(0, 40 * 24).map(lambda h: BASE + timedelta(hours=h)),
        source=st.sampled_from(["tiingo", "yfinance"]),
        value=st.floats(1, 1000),
    ),
    max_size=60,
)
instants = st.integers(0, 40 * 24).map(lambda h: BASE + timedelta(hours=h))


@settings(max_examples=300)
@given(facts=facts_strategy, later=facts_strategy, as_of=instants)
def test_future_knowledge_never_changes_the_past(
    facts: list[Fact], later: list[Fact], as_of: datetime
) -> None:
    # Facts learned strictly after as_of, about any event date.
    future = [f for f in later if f.known_at > as_of]

    assert select_as_of(facts + future, as_of) == select_as_of(facts, as_of)


@given(facts=facts_strategy, as_of=instants)
def test_never_returns_unknown_or_future_events(facts: list[Fact], as_of: datetime) -> None:
    for fact in select_as_of(facts, as_of).values():
        assert fact.known_at <= as_of
        assert fact.event_date <= as_of.date()


def test_newest_version_and_preferred_source_win() -> None:
    day = date(2025, 1, 2)
    old = Fact("AAA", day, BASE + timedelta(days=2), "tiingo", 10.0)
    revised = Fact("AAA", day, BASE + timedelta(days=5), "tiingo", 10.5)
    backup = Fact("AAA", day, BASE + timedelta(days=6), "yfinance", 9.0)

    assert select_as_of([old, revised, backup], BASE + timedelta(days=3))[("AAA", day)] == old
    assert select_as_of([old, revised, backup], BASE + timedelta(days=9))[("AAA", day)] == revised
