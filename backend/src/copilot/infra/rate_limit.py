"""Distributed token-bucket rate limiting in Redis (DDIA ch. 2).

Free tiers have hard budgets (Tiingo: 50/hour *and* 1000/day). Every
process that calls a provider shares the same buckets in Redis, and
one Lua script checks and debits all of a provider's buckets
atomically, so concurrent workers can never overspend.

Time comes from Redis (``TIME``), one clock for all workers, rather
than from each process's wall clock.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from redis.asyncio import Redis

from copilot.ports.errors import ProviderRateLimited

# KEYS: one per bucket. ARGV: pairs of (capacity, refill_per_ms) per bucket.
# Returns 0 when a token was taken from every bucket, else ms to wait.
_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local wait = 0
local state = {}
for i, key in ipairs(KEYS) do
  local capacity = tonumber(ARGV[2 * i - 1])
  local rate = tonumber(ARGV[2 * i])
  local data = redis.call('HMGET', key, 'tokens', 'ts')
  local tokens = tonumber(data[1]) or capacity
  local ts = tonumber(data[2]) or now
  tokens = math.min(capacity, tokens + (now - ts) * rate)
  state[i] = tokens
  if tokens < 1 then
    wait = math.max(wait, math.ceil((1 - tokens) / rate))
  end
end
if wait > 0 then
  return wait
end
for i, key in ipairs(KEYS) do
  local capacity = tonumber(ARGV[2 * i - 1])
  local rate = tonumber(ARGV[2 * i])
  redis.call('HSET', key, 'tokens', state[i] - 1, 'ts', now)
  redis.call('PEXPIRE', key, math.ceil(capacity / rate) + 1000)
end
return 0
"""


@dataclass(frozen=True, slots=True)
class Limit:
    """``capacity`` requests per ``per_seconds`` window, refilled continuously."""

    capacity: int
    per_seconds: float

    @property
    def refill_per_ms(self) -> float:
        return self.capacity / (self.per_seconds * 1000)


class RateLimiter:
    """All buckets for one provider."""

    def __init__(self, redis: Redis, provider: str, limits: list[Limit]) -> None:
        if not limits:
            raise ValueError("at least one limit is required")
        self._redis = redis
        self.provider = provider
        self._limits = limits
        self._keys = [f"ratelimit:{provider}:{lim.capacity}/{lim.per_seconds:g}s" for lim in limits]
        self._script = redis.register_script(_LUA)

    async def try_acquire(self) -> float:
        """Take one token from every bucket. Returns 0.0 on success, else seconds to wait."""
        args: list[float] = []
        for lim in self._limits:
            args += [lim.capacity, lim.refill_per_ms]
        wait_ms = await self._script(keys=self._keys, args=args)
        return int(wait_ms) / 1000

    async def acquire(self) -> None:
        """Take a token or raise ``ProviderRateLimited`` with the wait time."""
        wait = await self.try_acquire()
        if wait > 0:
            raise ProviderRateLimited(self.provider, "local rate budget exhausted", wait)


def redis_check(redis: Redis) -> Callable[[], Awaitable[None]]:
    """Readiness check: Redis answers PING."""

    async def check() -> None:
        await redis.ping()

    return check
