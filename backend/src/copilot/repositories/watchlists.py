"""Persistence for watchlists (app.watchlists), with compare-and-set updates."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import watchlists


@dataclass(frozen=True, slots=True)
class StoredWatchlist:
    id: int
    idempotency_key: str
    request_hash: str
    name: str
    symbols: list[str]
    version: int
    created_at: datetime
    updated_at: datetime


class WatchlistRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self, *, idempotency_key: str, request_hash: str, name: str, symbols: Sequence[str]
    ) -> tuple[StoredWatchlist, bool]:
        """Insert, or return the watchlist already created with this key."""
        row = (
            await self._session.execute(
                insert(watchlists)
                .values(
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    name=name,
                    symbols=list(symbols),
                )
                .on_conflict_do_nothing(index_elements=[watchlists.c.idempotency_key])
                .returning(watchlists)
            )
        ).first()
        if row is not None:
            return StoredWatchlist(**row._mapping), True
        existing = (
            await self._session.execute(
                select(watchlists).where(watchlists.c.idempotency_key == idempotency_key)
            )
        ).one()
        return StoredWatchlist(**existing._mapping), False

    async def get(self, watchlist_id: int) -> StoredWatchlist | None:
        row = (
            await self._session.execute(select(watchlists).where(watchlists.c.id == watchlist_id))
        ).first()
        return StoredWatchlist(**row._mapping) if row else None

    async def all(self) -> list[StoredWatchlist]:
        rows = await self._session.execute(select(watchlists).order_by(watchlists.c.id))
        return [StoredWatchlist(**r._mapping) for r in rows]

    async def update_if_version(
        self, watchlist_id: int, expected_version: int, *, name: str, symbols: Sequence[str]
    ) -> StoredWatchlist | None:
        """Apply the change only if nobody else changed the row since ``expected_version``.

        One statement, so the check and the write can't be separated by a
        concurrent update. ``None`` means the version (or the row) is gone.
        """
        row = (
            await self._session.execute(
                update(watchlists)
                .where(watchlists.c.id == watchlist_id, watchlists.c.version == expected_version)
                .values(
                    name=name,
                    symbols=list(symbols),
                    version=watchlists.c.version + 1,
                    updated_at=func.now(),
                )
                .returning(watchlists)
            )
        ).first()
        return StoredWatchlist(**row._mapping) if row else None

    async def delete_if_version(self, watchlist_id: int, expected_version: int) -> bool:
        result = await self._session.execute(
            delete(watchlists)
            .where(watchlists.c.id == watchlist_id, watchlists.c.version == expected_version)
            .returning(watchlists.c.id)
        )
        return result.first() is not None
