"""Watchlists: idempotent creation, optimistic-concurrency updates (DDIA ch. 8)."""

import hashlib
import json
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.errors import InvalidRequestError, NotFoundError, PreconditionFailedError
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.watchlists import StoredWatchlist, WatchlistRepository


async def _clean_symbols(session: AsyncSession, symbols: Sequence[str], limit: int) -> list[str]:
    """Upper case, duplicates dropped (first one kept), every symbol a known instrument."""
    cleaned = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    if len(cleaned) > limit:
        raise InvalidRequestError(f"A watchlist holds at most {limit} symbols.")
    known = await InstrumentRepository(session).ids_by_symbol()
    unknown = [s for s in cleaned if s not in known]
    if unknown:
        raise InvalidRequestError(f"Unknown symbols: {', '.join(unknown)}.")
    return cleaned


async def create_watchlist(
    session: AsyncSession, *, idempotency_key: str, name: str, symbols: Sequence[str], limit: int
) -> tuple[StoredWatchlist, bool]:
    """Create once per key. Returns the watchlist and whether this call created it.

    Raises:
        InvalidRequestError: unknown symbols, too many, or a key reused for
            a different request.
    """
    cleaned = await _clean_symbols(session, symbols, limit)
    digest = hashlib.sha256(json.dumps([name, cleaned]).encode()).hexdigest()
    stored, created = await WatchlistRepository(session).create(
        idempotency_key=idempotency_key, request_hash=digest, name=name, symbols=cleaned
    )
    await session.commit()
    if stored.request_hash != digest:
        raise InvalidRequestError(
            "Idempotency-Key was already used for a different request. Use a new key."
        )
    return stored, created


async def get_watchlist(session: AsyncSession, watchlist_id: int) -> StoredWatchlist:
    stored = await WatchlistRepository(session).get(watchlist_id)
    if stored is None:
        raise NotFoundError(f"Watchlist {watchlist_id} does not exist.")
    return stored


async def list_watchlists(session: AsyncSession) -> list[StoredWatchlist]:
    return await WatchlistRepository(session).all()


async def update_watchlist(
    session: AsyncSession,
    watchlist_id: int,
    expected_version: int,
    *,
    name: str,
    symbols: Sequence[str],
    limit: int,
) -> StoredWatchlist:
    """Replace name and symbols if the client saw the current version.

    Raises:
        NotFoundError: no such watchlist.
        PreconditionFailedError: someone changed it since the client read it.
    """
    cleaned = await _clean_symbols(session, symbols, limit)
    repo = WatchlistRepository(session)
    updated = await repo.update_if_version(
        watchlist_id, expected_version, name=name, symbols=cleaned
    )
    if updated is None:
        await get_watchlist(session, watchlist_id)  # 404 if it's gone, else a version clash
        raise PreconditionFailedError(
            "The watchlist changed since you loaded it. Reload and apply your change again."
        )
    await session.commit()
    return updated


async def delete_watchlist(session: AsyncSession, watchlist_id: int, expected_version: int) -> None:
    """Delete if the client saw the current version.

    Raises:
        NotFoundError: no such watchlist.
        PreconditionFailedError: someone changed it since the client read it.
    """
    if not await WatchlistRepository(session).delete_if_version(watchlist_id, expected_version):
        await get_watchlist(session, watchlist_id)
        raise PreconditionFailedError(
            "The watchlist changed since you loaded it. Reload before deleting."
        )
    await session.commit()
