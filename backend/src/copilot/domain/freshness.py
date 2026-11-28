"""How stale is a piece of market data? Measured in trading sessions.

"Two days old" means nothing on a Monday after a long weekend, so
staleness counts NYSE sessions that have closed since the data's own
session, not calendar days. The API returns it with every response
instead of pretending data is current (DDIA ch. 13: timeliness may be
violated, as long as it is visible).
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from copilot.domain.calendar import NyseCalendar

FreshnessStatus = Literal["fresh", "delayed", "stale", "missing"]


@dataclass(frozen=True, slots=True)
class Freshness:
    data_as_of: date | None
    """Session of the newest data, or None when there is none."""
    expected: date
    """The most recent session that has closed."""
    sessions_behind: int | None
    """Closed sessions after ``data_as_of`` up to ``expected``. None without data."""
    status: FreshnessStatus


def freshness(data_as_of: date | None, now: datetime, calendar: NyseCalendar) -> Freshness:
    """Staleness of data whose newest session is ``data_as_of``, at ``now``.

    - fresh: the latest closed session is there;
    - delayed: one session behind, the normal state for the hours between
      the close and the nightly ingestion;
    - stale: two or more sessions behind, something is wrong upstream;
    - missing: no data at all.
    """
    expected = calendar.last_closed_session(now)
    if data_as_of is None:
        return Freshness(None, expected, None, "missing")
    behind = len([d for d in calendar.sessions(data_as_of, expected) if d > data_as_of])
    status: FreshnessStatus = "fresh" if behind == 0 else "delayed" if behind == 1 else "stale"
    return Freshness(data_as_of, expected, behind, status)
