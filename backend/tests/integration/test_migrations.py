import asyncio

from alembic import command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from copilot.infra.db import SCHEMAS, database_check
from tests.integration.conftest import alembic_config


async def _schemas(url: str) -> set[str]:
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT schema_name FROM information_schema.schemata"))
        names = {r[0] for r in rows}
    await engine.dispose()
    return names


def test_upgrade_and_downgrade_roundtrip(pg_url: str) -> None:
    cfg = alembic_config(pg_url)

    command.upgrade(cfg, "head")
    assert set(SCHEMAS) <= asyncio.run(_schemas(pg_url))

    command.downgrade(cfg, "base")
    assert not set(SCHEMAS) & asyncio.run(_schemas(pg_url))

    command.upgrade(cfg, "head")  # leave the DB migrated for other tests


async def test_database_readiness_check(engine) -> None:  # type: ignore[no-untyped-def]
    await database_check(engine)()
