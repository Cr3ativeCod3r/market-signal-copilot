"""Read-side use case for the signals screen. Database only."""

import base64
import binascii
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.domain.errors import InvalidRequestError, NotFoundError
from copilot.domain.freshness import Freshness, freshness
from copilot.ports.clock import Clock
from copilot.repositories.dashboard import DashboardReader


@dataclass(frozen=True, slots=True)
class Cursor:
    """Where the next page starts. Pins the session so pages stay consistent."""

    as_of_date: date
    model_version: str
    direction: str | None
    score: float
    symbol: str

    def encode(self) -> str:
        day = self.as_of_date.isoformat()
        raw = json.dumps([day, self.model_version, self.direction, self.score, self.symbol])
        return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")

    @classmethod
    def decode(cls, token: str) -> "Cursor":
        try:
            padded = token + "=" * (-len(token) % 4)
            day, model, direction, score, symbol = json.loads(base64.urlsafe_b64decode(padded))
            return cls(date.fromisoformat(day), str(model), direction, float(score), str(symbol))
        except (ValueError, TypeError, binascii.Error) as exc:
            raise InvalidRequestError("Malformed cursor.") from exc


@dataclass(frozen=True, slots=True)
class SignalPage:
    as_of_date: date
    model_version: str
    rows: Sequence[dict[str, Any]]
    next_cursor: str | None
    freshness: Freshness


async def list_signals(
    session: AsyncSession,
    clock: Clock,
    calendar: NyseCalendar,
    *,
    model_version: str,
    limit: int,
    as_of_date: date | None = None,
    direction: str | None = None,
    cursor: str | None = None,
) -> SignalPage:
    """A page of one session's signals for one model, best score first.

    Without ``as_of_date`` the newest session in the read model is used.
    A cursor carries the session, model and filter it was issued for, so a
    refresh of the view between two pages can't mix sessions.

    Raises:
        NotFoundError: no signals for that model.
        InvalidRequestError: a malformed cursor, or one issued for another query.
    """
    reader = DashboardReader(session)
    after: tuple[float, str] | None = None
    if cursor is not None:
        c = Cursor.decode(cursor)
        if (
            c.model_version != model_version
            or c.direction != direction
            or (as_of_date is not None and as_of_date != c.as_of_date)
        ):
            raise InvalidRequestError("Cursor was issued for a different query.")
        as_of_date, after = c.as_of_date, (c.score, c.symbol)
    if as_of_date is None:
        as_of_date = await reader.latest_session(model_version)
        if as_of_date is None:
            raise NotFoundError(f"No signals for model {model_version!r}.")
    rows = await reader.page(
        as_of_date=as_of_date,
        model_version=model_version,
        limit=limit + 1,  # one extra row says whether another page exists
        direction=direction,
        after=after,
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        next_cursor = Cursor(
            as_of_date, model_version, direction, float(last["score"]), str(last["symbol"])
        ).encode()
    return SignalPage(
        as_of_date, model_version, rows, next_cursor, freshness(as_of_date, clock.now(), calendar)
    )
