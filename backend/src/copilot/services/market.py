"""Read-side use cases for instruments and prices. Database only, never a provider."""

from dataclasses import dataclass
from datetime import date

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.domain.errors import InvalidRequestError, NotFoundError
from copilot.domain.freshness import Freshness, freshness
from copilot.domain.instruments import Instrument
from copilot.ports.clock import Clock
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.prices import PriceReader


@dataclass(frozen=True, slots=True)
class TickerView:
    instrument: Instrument
    freshness: Freshness


@dataclass(frozen=True, slots=True)
class BarsView:
    symbol: str
    bars: pd.DataFrame
    """bar_date, open, high, low, close, adj_close, volume, source."""
    freshness: Freshness


class MarketData:
    """Instruments and bars as our database knows them now."""

    def __init__(self, session: AsyncSession, clock: Clock, calendar: NyseCalendar) -> None:
        self._session = session
        self._clock = clock
        self._calendar = calendar

    async def _instrument(self, symbol: str) -> Instrument:
        instrument = await InstrumentRepository(self._session).get(symbol.upper())
        if instrument is None:
            raise NotFoundError(f"Unknown symbol {symbol.upper()!r}.")
        return instrument

    async def _freshness(self, symbol: str) -> Freshness:
        now = self._clock.now()
        latest = await PriceReader(self._session).latest_bar_date(symbol, now)
        return freshness(latest, now, self._calendar)

    async def ticker(self, symbol: str) -> TickerView:
        instrument = await self._instrument(symbol)
        return TickerView(instrument, await self._freshness(instrument.symbol))

    async def bars(self, symbol: str, start: date, end: date, max_sessions: int) -> BarsView:
        """Bars in ``[start, end]``.

        Raises:
            NotFoundError: unknown symbol.
            InvalidRequestError: ``start`` after ``end``, or a range of more
                than ``max_sessions`` trading sessions.
        """
        if start > end:
            raise InvalidRequestError("start must not be after end.")
        cal = self._calendar
        if len(cal.sessions(cal.clamp(start), cal.clamp(end))) > max_sessions:
            raise InvalidRequestError(f"Range covers more than {max_sessions} sessions.")
        instrument = await self._instrument(symbol)
        frame = await PriceReader(self._session).bars_as_of(
            [instrument.symbol], start, end, self._clock.now()
        )
        return BarsView(instrument.symbol, frame, await self._freshness(instrument.symbol))
