"""Zombie worker test: a paused worker must not overwrite newer results."""

import asyncio
import uuid

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.db import create_session_factory
from copilot.jobs.fencing import FencedOffError, LeaseManager, check_fence


async def test_stale_lease_holder_is_fenced_off(engine: AsyncEngine, redis: Redis) -> None:
    sessions = create_session_factory(engine)
    leases = LeaseManager(redis, sessions)
    key = uuid.uuid4().hex

    worker_a = await leases.acquire("features", key, ttl_seconds=0.1)
    assert worker_a is not None
    assert await leases.acquire("features", key, ttl_seconds=10) is None  # held

    await asyncio.sleep(0.15)  # A "pauses" past its TTL

    worker_b = await leases.acquire("features", key, ttl_seconds=10)
    assert worker_b is not None
    assert worker_b.token > worker_a.token
    async with sessions() as s, s.begin():
        await check_fence(s, worker_b)  # B writes

    async with sessions() as s, s.begin():  # A wakes up and tries to write
        with pytest.raises(FencedOffError, match="stale"):
            await check_fence(s, worker_a)


async def test_same_token_can_write_repeatedly(engine: AsyncEngine, redis: Redis) -> None:
    sessions = create_session_factory(engine)
    lease = await LeaseManager(redis, sessions).acquire("features", uuid.uuid4().hex, 10)
    assert lease is not None

    for _ in range(3):
        async with sessions() as s, s.begin():
            await check_fence(s, lease)


async def test_release_only_deletes_own_lease(engine: AsyncEngine, redis: Redis) -> None:
    leases = LeaseManager(redis, create_session_factory(engine))
    key = uuid.uuid4().hex
    old = await leases.acquire("p", key, 0.05)
    await asyncio.sleep(0.08)
    new = await leases.acquire("p", key, 10)
    assert old is not None
    assert new is not None

    await leases.release(old)  # must not free the new holder's lease

    assert await leases.acquire("p", key, 10) is None
