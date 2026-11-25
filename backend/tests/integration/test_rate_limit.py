import asyncio

import pytest
from redis.asyncio import Redis

from copilot.infra.rate_limit import Limit, RateLimiter
from copilot.ports.errors import ProviderRateLimited


async def test_never_exceeds_capacity_under_concurrency(redis: Redis) -> None:
    limiter = RateLimiter(redis, "p", [Limit(capacity=10, per_seconds=3600)])

    results = await asyncio.gather(*(limiter.try_acquire() for _ in range(50)))

    assert sum(1 for wait in results if wait == 0) == 10
    assert all(wait > 0 for wait in results if wait != 0)


async def test_all_buckets_must_have_tokens(redis: Redis) -> None:
    # Generous hourly bucket, tiny burst bucket: the tighter one wins.
    limiter = RateLimiter(redis, "p", [Limit(100, 3600), Limit(2, 3600)])

    waits = [await limiter.try_acquire() for _ in range(3)]

    assert waits[:2] == [0, 0]
    assert waits[2] > 0


async def test_refills_over_time(redis: Redis) -> None:
    limiter = RateLimiter(redis, "p", [Limit(capacity=2, per_seconds=0.2)])  # 10 tokens/s
    await limiter.try_acquire()
    await limiter.try_acquire()
    assert await limiter.try_acquire() > 0

    await asyncio.sleep(0.15)

    assert await limiter.try_acquire() == 0


async def test_acquire_raises_with_retry_after(redis: Redis) -> None:
    limiter = RateLimiter(redis, "tiingo", [Limit(1, 3600)])
    await limiter.acquire()

    with pytest.raises(ProviderRateLimited) as info:
        await limiter.acquire()

    assert info.value.retry_after == pytest.approx(3600, rel=0.01)
