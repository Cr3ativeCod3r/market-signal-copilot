from datetime import UTC, date, datetime

import pytest

from copilot.domain.calendar import NyseCalendar
from copilot.domain.freshness import freshness

CAL = NyseCalendar()
# Monday 2025-03-31, 22:00 UTC: after the 20:00 UTC close (EDT).
MONDAY_NIGHT = datetime(2025, 3, 31, 22, tzinfo=UTC)


@pytest.mark.parametrize(
    ("data_as_of", "behind", "status"),
    [
        (date(2025, 3, 31), 0, "fresh"),
        (date(2025, 3, 28), 1, "delayed"),  # Friday: one session, not three days
        (date(2025, 3, 26), 3, "stale"),
    ],
)
def test_counts_sessions_not_days(data_as_of: date, behind: int, status: str) -> None:
    result = freshness(data_as_of, MONDAY_NIGHT, CAL)
    assert result.expected == date(2025, 3, 31)
    assert (result.sessions_behind, result.status) == (behind, status)


def test_before_the_close_yesterday_is_fresh() -> None:
    monday_noon = datetime(2025, 3, 31, 16, tzinfo=UTC)
    assert freshness(date(2025, 3, 28), monday_noon, CAL).status == "fresh"


def test_holidays_are_not_sessions() -> None:
    # Good Friday 2025-04-18: the exchange is closed, so Thursday's data is fresh.
    saturday = datetime(2025, 4, 19, 12, tzinfo=UTC)
    assert freshness(date(2025, 4, 17), saturday, CAL).status == "fresh"


def test_no_data_is_missing() -> None:
    result = freshness(None, MONDAY_NIGHT, CAL)
    assert (result.status, result.sessions_behind, result.data_as_of) == ("missing", None, None)
