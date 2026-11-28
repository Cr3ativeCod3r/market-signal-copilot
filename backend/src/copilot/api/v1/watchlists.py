"""Watchlists. Reads return an ETag; updates and deletes must send it back in If-Match."""

import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Header, Response, status
from pydantic import BaseModel, Field

from copilot.api.deps import IdempotencyKey, SessionDep, SettingsDep
from copilot.domain.errors import PreconditionFailedError, PreconditionRequiredError
from copilot.repositories.watchlists import StoredWatchlist
from copilot.services import watchlists as service

router = APIRouter(prefix="/v1/watchlists", tags=["watchlists"])

_ETAG = re.compile(r'^(?:W/)?"v(\d+)"$')

IfMatch = Annotated[
    str | None,
    Header(alias="If-Match", description="The ETag from your last read of this watchlist."),
]


def etag(version: int) -> str:
    return f'"v{version}"'


def expected_version(if_match: str | None) -> int:
    """The version the client last saw, from If-Match.

    Raises:
        PreconditionRequiredError: no If-Match (an update must say what it read).
        PreconditionFailedError: an If-Match that can't match any version.
    """
    if if_match is None:
        raise PreconditionRequiredError("Send If-Match with the ETag you last read.")
    match = _ETAG.match(if_match.strip())
    if match is None:
        raise PreconditionFailedError("If-Match does not match the current version.")
    return int(match.group(1))


class WatchlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    symbols: list[str] = Field(description="US tickers in our universe; duplicates are dropped.")


class Watchlist(BaseModel):
    id: int
    name: str
    symbols: list[str]
    version: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, w: StoredWatchlist) -> "Watchlist":
        return cls(
            id=w.id,
            name=w.name,
            symbols=w.symbols,
            version=w.version,
            created_at=w.created_at,
            updated_at=w.updated_at,
        )


CONFLICTS = {
    404: {"description": "Unknown watchlist"},
    412: {"description": "Changed since you read it (stale ETag)"},
    428: {"description": "If-Match missing"},
}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_watchlist(
    body: WatchlistIn,
    idempotency_key: IdempotencyKey,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> Watchlist:
    """Create a watchlist. Sending the same key again returns the same watchlist."""
    stored, created = await service.create_watchlist(
        session,
        idempotency_key=idempotency_key,
        name=body.name,
        symbols=body.symbols,
        limit=settings.watchlist_max_symbols,
    )
    response.headers["Location"] = f"/v1/watchlists/{stored.id}"
    response.headers["ETag"] = etag(stored.version)
    if not created:
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotent-Replayed"] = "true"
    return Watchlist.of(stored)


@router.get("")
async def list_watchlists(session: SessionDep) -> list[Watchlist]:
    return [Watchlist.of(w) for w in await service.list_watchlists(session)]


@router.get("/{watchlist_id}", responses={404: CONFLICTS[404]})
async def get_watchlist(watchlist_id: int, response: Response, session: SessionDep) -> Watchlist:
    """A watchlist, with its version as the ETag header."""
    stored = await service.get_watchlist(session, watchlist_id)
    response.headers["ETag"] = etag(stored.version)
    return Watchlist.of(stored)


@router.put("/{watchlist_id}", responses=CONFLICTS)  # type: ignore[arg-type]
async def replace_watchlist(
    watchlist_id: int,
    body: WatchlistIn,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    if_match: IfMatch = None,
) -> Watchlist:
    """Replace a watchlist, only if it hasn't changed since your read (compare-and-set)."""
    stored = await service.update_watchlist(
        session,
        watchlist_id,
        expected_version(if_match),
        name=body.name,
        symbols=body.symbols,
        limit=settings.watchlist_max_symbols,
    )
    response.headers["ETag"] = etag(stored.version)
    return Watchlist.of(stored)


@router.delete(
    "/{watchlist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=CONFLICTS,  # type: ignore[arg-type]
)
async def delete_watchlist(
    watchlist_id: int, session: SessionDep, if_match: IfMatch = None
) -> None:
    """Delete a watchlist, only if it hasn't changed since your read."""
    await service.delete_watchlist(session, watchlist_id, expected_version(if_match))
