from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.domain.macro import (
    FED_FUNDS,
    TERM_SPREAD,
    VIX,
    MacroFact,
    available_at,
    regime_as_of,
    regime_timeline,
)

FETCHED = datetime(2025, 1, 1, tzinfo=UTC)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def close(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 21, tzinfo=UTC)  # 16:00 New York (EST)


def fact(series: str, obs: date, vintage: date, value: float | None) -> MacroFact:
    return MacroFact(series, obs, vintage, value, FETCHED)


def test_vintage_counts_from_the_end_of_its_day_in_new_york() -> None:
    assert available_at(date(2025, 1, 6)) == datetime(2025, 1, 7, 5, tzinfo=UTC)  # EST
    assert available_at(date(2025, 7, 7)) == datetime(2025, 7, 8, 4, tzinfo=UTC)  # EDT


def test_known_values() -> None:
    facts = [
        fact(VIX, date(2025, 3, 3), date(2025, 3, 4), 18.5),
        fact(TERM_SPREAD, date(2025, 3, 3), date(2025, 3, 4), -0.12),
        fact(FED_FUNDS, date(2024, 12, 1), date(2024, 12, 2), 4.58),
        fact(FED_FUNDS, date(2025, 3, 3), date(2025, 3, 4), 4.33),
    ]
    regime = regime_as_of(facts, close(date(2025, 3, 5)), NOW)

    assert regime.as_features() == pytest.approx(
        {"vix": 18.5, "term_spread": -0.12, "curve_inverted": 1.0, "fed_funds_change_3m": -0.25}
    )
    assert regime.latest[VIX] == date(2025, 3, 3)


def test_same_day_vintage_is_not_used_at_that_close() -> None:
    facts = [fact(VIX, date(2025, 3, 3), date(2025, 3, 4), 18.5)]
    assert regime_as_of(facts, close(date(2025, 3, 4)), NOW).vix is None
    assert regime_as_of(facts, close(date(2025, 3, 5)), NOW).vix == 18.5


def test_revision_only_visible_after_its_vintage() -> None:
    facts = [
        fact(TERM_SPREAD, date(2025, 1, 2), date(2025, 1, 3), 0.31),
        fact(TERM_SPREAD, date(2025, 1, 2), date(2025, 1, 8), 0.33),
    ]
    assert regime_as_of(facts, close(date(2025, 1, 7)), NOW).term_spread == 0.31
    assert regime_as_of(facts, close(date(2025, 1, 9)), NOW).term_spread == 0.33


def test_missing_value_falls_back_to_last_published_one() -> None:
    facts = [
        fact(VIX, date(2025, 1, 2), date(2025, 1, 3), 17.0),
        fact(VIX, date(2025, 1, 3), date(2025, 1, 6), None),  # holiday "."
    ]
    regime = regime_as_of(facts, close(date(2025, 1, 8)), NOW)
    assert (regime.vix, regime.latest[VIX]) == (17.0, date(2025, 1, 2))


def test_facts_fetched_after_known_by_are_ignored() -> None:
    late = MacroFact(VIX, date(2025, 1, 2), date(2025, 1, 3), 17.0, NOW + timedelta(days=1))
    assert regime_as_of([late], close(date(2025, 1, 8)), NOW).vix is None


START = date(2025, 1, 1)
days = st.integers(0, 60).map(lambda n: START + timedelta(days=n))
facts_strategy = st.lists(
    st.builds(
        lambda series, obs, lag, value, fetched_h: MacroFact(
            series,
            obs,
            obs + timedelta(days=lag),
            value,
            FETCHED + timedelta(hours=fetched_h),
        ),
        st.sampled_from([VIX, TERM_SPREAD, FED_FUNDS]),
        days,
        st.integers(0, 10),
        st.one_of(st.none(), st.floats(-5, 80, allow_nan=False)),
        st.integers(0, 24 * 90),
    ),
    max_size=60,
)
cutoffs = st.lists(days.map(close), min_size=1, max_size=8)


@settings(max_examples=80, deadline=None)
@given(facts=facts_strategy, when=cutoffs, known_h=st.integers(0, 24 * 90))
def test_timeline_matches_specification(
    facts: list[MacroFact], when: list[datetime], known_h: int
) -> None:
    known_by = FETCHED + timedelta(hours=known_h)
    expected = [regime_as_of(facts, c, known_by) for c in when]
    assert regime_timeline(facts, when, known_by) == expected


@settings(max_examples=80, deadline=None)
@given(facts=facts_strategy, extra=facts_strategy, day=days)
def test_later_vintages_never_change_an_earlier_day(
    facts: list[MacroFact], extra: list[MacroFact], day: date
) -> None:
    cutoff = close(day)
    later = [f for f in extra if available_at(f.vintage_date) > cutoff]
    assert regime_as_of(facts + later, cutoff, NOW) == regime_as_of(facts, cutoff, NOW)
