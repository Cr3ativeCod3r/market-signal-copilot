"""Alembic environment (async).

Migrations are hand-written on purpose: the schema relies on constraints,
partial indexes and defaults (e.g. ``known_at DEFAULT now()``) that
autogenerate doesn't express well. The URL comes from settings unless a
caller (tests) sets ``sqlalchemy.url`` explicitly.
"""

import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from copilot.infra.settings import get_settings

config = context.config


def _url() -> str:
    return config.get_main_option("sqlalchemy.url") or str(get_settings().database_url)


def run_migrations_offline() -> None:
    context.configure(url=_url(), literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def _run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
