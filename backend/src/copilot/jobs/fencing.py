"""Leases with fencing tokens (DDIA ch. 9, "Distributed Locks and Leases").

A Redis lease (``SET NX PX``) keeps two workers from *starting* the same
partition. It can't guarantee they won't both *write*: a worker can pause
(GC, network) past its TTL, another worker takes over, and the first one
wakes up still believing it holds the lease. That's a zombie.

So every lease comes with a fencing token from a Postgres sequence
(monotonically increasing), and the database itself rejects writes that
carry a token older than the newest one it has seen for that partition.
The check runs in the same transaction as the write.
"""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_RELEASE_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


class FencedOffError(Exception):
    """A newer lease holder exists. This worker must stop writing."""


@dataclass(frozen=True, slots=True)
class Lease:
    pipeline: str
    partition_key: str
    token: int


class LeaseManager:
    def __init__(self, redis: Redis, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._redis = redis
        self._sessions = sessions
        self._release = redis.register_script(_RELEASE_LUA)

    @staticmethod
    def _key(pipeline: str, partition_key: str) -> str:
        return f"lease:{pipeline}:{partition_key}"

    async def acquire(self, pipeline: str, partition_key: str, ttl_seconds: float) -> Lease | None:
        """Return a lease with a fresh fencing token, or ``None`` if someone holds it."""
        async with self._sessions() as s:
            token = int(
                (await s.execute(text("SELECT nextval('ops.fencing_token_seq')"))).scalar_one()
            )
        acquired = await self._redis.set(
            self._key(pipeline, partition_key), str(token), nx=True, px=int(ttl_seconds * 1000)
        )
        return Lease(pipeline, partition_key, token) if acquired else None

    async def release(self, lease: Lease) -> None:
        """Release only if we still own it (never delete someone else's lease)."""
        await self._release(
            keys=[self._key(lease.pipeline, lease.partition_key)], args=[str(lease.token)]
        )


async def check_fence(session: AsyncSession, lease: Lease) -> None:
    """Record ``lease.token`` for the partition, or raise if a newer token was seen.

    Call inside the transaction that performs the protected writes, so the
    check and the writes commit or roll back together.
    """
    accepted = (
        await session.execute(
            text("""
                INSERT INTO ops.partition_fence (pipeline, partition_key, last_fencing_token)
                VALUES (:pipeline, :key, :token)
                ON CONFLICT (pipeline, partition_key) DO UPDATE
                SET last_fencing_token = EXCLUDED.last_fencing_token
                WHERE ops.partition_fence.last_fencing_token <= EXCLUDED.last_fencing_token
                RETURNING last_fencing_token
            """),
            {"pipeline": lease.pipeline, "key": lease.partition_key, "token": lease.token},
        )
    ).first()
    if accepted is None:
        raise FencedOffError(
            f"token {lease.token} is stale for {lease.pipeline}/{lease.partition_key}"
        )
