"""Integration fixtures: real Postgres and Redis in containers (no DB mocks)."""

import os

# Containers are stopped by their context managers. The Ryuk reaper sidecar
# only adds a flaky extra container on Docker Desktop, so it is disabled.
os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

BACKEND = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.path):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def pg_url() -> Iterator[str]:
    with PostgresContainer("postgres:17-alpine", driver="asyncpg") as pg:
        yield pg.get_connection_url()


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="session")
def migrated_url(pg_url: str) -> str:
    command.upgrade(alembic_config(pg_url), "head")
    return pg_url


@pytest.fixture
async def engine(migrated_url: str) -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(migrated_url)
    yield eng
    await eng.dispose()


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    with RedisContainer("redis:7-alpine") as container:
        host = container.get_container_host_ip()
        yield f"redis://{host}:{container.get_exposed_port(6379)}/0"


@pytest.fixture
async def redis(redis_url: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(redis_url)
    await client.flushdb()
    yield client
    await client.aclose()


@pytest.fixture
def api_factory(migrated_url: str, redis_url: str):  # type: ignore[no-untyped-def]
    """Build the real app against the test containers, with a chosen clock."""
    from datetime import datetime

    from copilot.api.app import create_app
    from copilot.infra.clock import FixedClock
    from copilot.infra.settings import Settings

    def build(now: datetime, llm=None, **overrides):  # type: ignore[no-untyped-def]
        settings = Settings(  # type: ignore[call-arg]
            env="test", database_url=migrated_url, redis_url=redis_url, _env_file=None, **overrides
        )
        return create_app(settings, clock=FixedClock(now), llm=llm)

    return build
