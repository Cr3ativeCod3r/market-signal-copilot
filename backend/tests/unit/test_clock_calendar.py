from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import FixedClock, SystemClock

cal = NyseCalendar()


def test_system_clock_is_utc_aware() -> None:
    assert SystemClock().now().tzinfo is UTC


def test_fixed_clock_normalizes_to_utc_and_advances() -> None:
    clock = FixedClock(datetime(2025, 1, 2, 10, tzinfo=timezone(timedelta(hours=-5))))
    assert clock.now() == datetime(2025, 1, 2, 15, tzinfo=UTC)

    clock.advance(timedelta(hours=1))
    assert clock.now().hour == 16


def test_fixed_clock_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FixedClock(datetime(2025, 1, 2))


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2025, 7, 4), False),  # Independence Day
        (date(2025, 12, 25), False),  # Christmas
        (date(2025, 7, 5), False),  # Saturday
        (date(2025, 7, 3), True),
    ],
)
def test_is_session(day: date, expected: bool) -> None:
    assert cal.is_session(day) is expected


def test_close_shifts_in_utc_across_dst() -> None:
    # 16:00 New York is 21:00 UTC in winter (EST) and 20:00 UTC in summer (EDT).
    assert cal.session_close(date(2025, 3, 7)).hour == 21
    assert cal.session_close(date(2025, 3, 10)).hour == 20


def test_early_close_day_after_thanksgiving() -> None:
    # 13:00 New York (EST) == 18:00 UTC
    assert cal.session_close(date(2025, 11, 28)) == datetime(2025, 11, 28, 18, tzinfo=UTC)


def test_sessions_skip_holidays() -> None:
    assert cal.sessions(date(2025, 7, 3), date(2025, 7, 7)) == [date(2025, 7, 3), date(2025, 7, 7)]


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (
            datetime(2025, 7, 3, 16, 59, tzinfo=UTC),
            date(2025, 7, 2),
        ),  # before 17:00 UTC close
        (datetime(2025, 7, 3, 17, 0, tzinfo=UTC), date(2025, 7, 3)),  # at early close
        (
            datetime(2025, 7, 7, 14, tzinfo=UTC),
            date(2025, 7, 3),
        ),  # Mon after holiday
        (datetime(2025, 7, 7, 20, 30, tzinfo=UTC), date(2025, 7, 7)),  # after Monday close
        (datetime(2025, 7, 5, 12, tzinfo=UTC), date(2025, 7, 3)),  # weekend
    ],
)
def test_last_closed_session(now: datetime, expected: date) -> None:
    assert cal.last_closed_session(now) == expected


def test_clamp_keeps_dates_inside_the_calendar() -> None:
    cal = NyseCalendar()
    assert cal.clamp(date(1990, 1, 1)) == cal.first_session
    assert cal.clamp(date(2999, 1, 1)) == cal.last_session
    assert cal.clamp(date(2025, 3, 28)) == date(2025, 3, 28)
