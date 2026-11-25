"""Persistence for instruments."""

from collections.abc import Sequence

from sqlalchemy import RowMapping, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.instruments import Instrument
from copilot.infra.tables import instruments

_FIELDS = ("name", "cik", "exchange", "sector", "is_etf", "sp500_added", "sp500_removed")


class InstrumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(self, items: Sequence[Instrument]) -> None:
        """Insert or update by symbol. Idempotent: rerunning changes nothing."""
        if not items:
            return
        rows = [{"symbol": i.symbol, **{f: getattr(i, f) for f in _FIELDS}} for i in items]
        stmt = insert(instruments).values(rows)
        changed = [instruments.c[f].is_distinct_from(stmt.excluded[f]) for f in _FIELDS]
        stmt = stmt.on_conflict_do_update(
            index_elements=[instruments.c.symbol],
            set_={**{f: stmt.excluded[f] for f in _FIELDS}, "updated_at": func.now()},
            where=or_(*changed),  # skip no-op updates so updated_at stays meaningful
        )
        await self._session.execute(stmt)

    async def get(self, symbol: str) -> Instrument | None:
        row = (
            (await self._session.execute(select(instruments).where(instruments.c.symbol == symbol)))
            .mappings()
            .first()
        )
        return _to_domain(row) if row else None

    async def ids_by_symbol(self) -> dict[str, int]:
        rows = await self._session.execute(select(instruments.c.symbol, instruments.c.id))
        return {symbol: id_ for symbol, id_ in rows.tuples()}

    async def all(self) -> list[Instrument]:
        rows = (await self._session.execute(select(instruments).order_by("symbol"))).mappings()
        return [_to_domain(r) for r in rows]


def _to_domain(row: RowMapping) -> Instrument:
    return Instrument(symbol=row["symbol"], **{f: row[f] for f in _FIELDS})
