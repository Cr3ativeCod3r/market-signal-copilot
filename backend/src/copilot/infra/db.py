"""Async SQLAlchemy engine and session factory."""

from collections.abc import AsyncIterator, Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from copilot.infra.settings import Settings

SCHEMAS = ("raw", "derived", "ops", "app")
"""raw = system of record (append-only), derived = rebuildable data,
ops = job bookkeeping, app = user-facing state (DDIA ch. 1)."""


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        str(settings.database_url),
        pool_pre_ping=True,
        pool_size=10,
        connect_args={"server_settings": {"timezone": "UTC"}},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def session_scope(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    """Yield a session that commits on success and rolls back on error."""
    async with factory() as session, session.begin():
        yield session


def database_check(engine: AsyncEngine) -> Callable[[], Awaitable[None]]:
    """Readiness check: a trivial query round-trip."""

    async def check() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    return check
