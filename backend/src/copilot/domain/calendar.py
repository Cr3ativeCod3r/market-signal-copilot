"""NYSE trading calendar.

A "trading day" comes from the exchange calendar, never from the system
date: it accounts for holidays, early closes (e.g. the day after
Thanksgiving) and daylight-saving shifts of the close in UTC.
"""

from datetime import date, datetime, timedelta
from functools import cache

import exchange_calendars as xcals
import pandas as pd


@cache
def _xnys() -> xcals.ExchangeCalendar:
    return xcals.get_calendar("XNYS", start="2000-01-01")


class NyseCalendar:
    """Thin wrapper over ``exchange_calendars`` for the NYSE (XNYS)."""

    def __init__(self) -> None:
        self._cal = _xnys()

    def is_session(self, day: date) -> bool:
        return bool(self._cal.is_session(pd.Timestamp(day)))

    def sessions(self, start: date, end: date) -> list[date]:
        """All trading sessions in ``[start, end]``."""
        return [ts.date() for ts in self._cal.sessions_in_range(start, end)]

    def session_close(self, day: date) -> datetime:
        """Close time of a session as an aware UTC datetime (early closes included)."""
        close = pd.Timestamp(self._cal.session_close(pd.Timestamp(day)))
        result: datetime = close.to_pydatetime()
        return result

    def last_closed_session(self, now: datetime) -> date:
        """The most recent session whose close is at or before ``now``."""
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        recent = self.sessions(now.date() - timedelta(days=14), now.date())
        return next(day for day in reversed(recent) if self.session_close(day) <= now)
