"""Point-in-time price reads. The only sanctioned way to read raw bars."""

from collections.abc import Sequence
from datetime import date, datetime

import pandas as pd
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.point_in_time import SOURCE_PRIORITY
from copilot.infra.tables import instruments, price_bars


class PriceReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def bars_as_of(
        self, symbols: Sequence[str], start: date, end: date, as_of: datetime
    ) -> pd.DataFrame:
        """Daily bars in ``[start, end]`` exactly as they were known at ``as_of``.

        Returns columns: symbol, bar_date, open, high, low, close, adj_close,
        volume, source, known_at. Sorted by symbol and date.
        """
        if as_of.tzinfo is None:
            raise ValueError("as_of must be timezone-aware")
        priority = case(SOURCE_PRIORITY, value=price_bars.c.source, else_=99)
        stmt = (
            select(
                instruments.c.symbol,
                price_bars.c.bar_date,
                price_bars.c.open,
                price_bars.c.high,
                price_bars.c.low,
                price_bars.c.close,
                price_bars.c.adj_close,
                price_bars.c.volume,
                price_bars.c.source,
                price_bars.c.known_at,
            )
            .join(instruments, instruments.c.id == price_bars.c.instrument_id)
            .where(
                instruments.c.symbol.in_(symbols),
                price_bars.c.bar_date.between(start, min(end, as_of.date())),
                price_bars.c.known_at <= as_of,
            )
            .ext(distinct_on(price_bars.c.instrument_id, price_bars.c.bar_date))
            .order_by(
                price_bars.c.instrument_id,
                price_bars.c.bar_date,
                priority,
                price_bars.c.known_at.desc(),
            )
        )
        rows = (await self._session.execute(stmt)).mappings().all()
        frame = pd.DataFrame(rows, columns=list(stmt.selected_columns.keys()))
        for col in ("open", "high", "low", "close", "adj_close"):
            frame[col] = frame[col].astype(float)
        return frame.sort_values(["symbol", "bar_date"]).reset_index(drop=True)

    async def latest_bar_date(self, symbol: str, as_of: datetime) -> date | None:
        """Session of the newest bar for ``symbol`` known at ``as_of``."""
        if as_of.tzinfo is None:
            raise ValueError("as_of must be timezone-aware")
        stmt = (
            select(func.max(price_bars.c.bar_date))
            .join(instruments, instruments.c.id == price_bars.c.instrument_id)
            .where(instruments.c.symbol == symbol, price_bars.c.known_at <= as_of)
        )
        latest: date | None = (await self._session.execute(stmt)).scalar_one_or_none()
        return latest
