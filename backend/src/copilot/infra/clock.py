"""Clock implementations (DDIA ch. 9: unreliable clocks).

Wall-clock time is injected through the ``Clock`` port so tests and
backtests can pin "now". Durations (timeouts, latency) must use
``time.monotonic()`` instead, which never jumps when NTP adjusts time.
"""

from datetime import UTC, datetime, timedelta


class SystemClock:
    """Real wall-clock time in UTC."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """A clock pinned to a given instant. Useful in tests and simulations."""

    def __init__(self, at: datetime) -> None:
        if at.tzinfo is None:
            raise ValueError("FixedClock needs a timezone-aware datetime")
        self._at = at.astimezone(UTC)

    def now(self) -> datetime:
        return self._at

    def advance(self, delta: timedelta) -> None:
        self._at += delta
