"""Persistence for backtest requests (app.backtest_requests), which double as the work queue."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import backtest_requests as requests


@dataclass(frozen=True, slots=True)
class StoredRequest:
    id: int
    idempotency_key: str
    request_hash: str
    snapshot_id: str
    config: dict[str, Any]
    seed: int
    status: str
    backtest_run_id: int | None
    error: str | None
    attempts: int
    claimed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class BacktestRequestRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, **values: Any) -> tuple[StoredRequest, bool]:
        """Insert a request, or return the one already stored under its key.

        Returns the stored request and whether this call created it. Two
        concurrent calls with one key both end up here with the same row:
        the UNIQUE constraint picks the winner, not application code.
        """
        inserted = (
            await self._session.execute(
                insert(requests)
                .values(**values)
                .on_conflict_do_nothing(index_elements=[requests.c.idempotency_key])
                .returning(requests)
            )
        ).first()
        if inserted is not None:
            return StoredRequest(**inserted._mapping), True
        existing = await self.by_key(values["idempotency_key"])
        if existing is None:
            raise RuntimeError("request vanished after a key conflict")
        return existing, False

    async def by_key(self, key: str) -> StoredRequest | None:
        row = (
            await self._session.execute(select(requests).where(requests.c.idempotency_key == key))
        ).first()
        return StoredRequest(**row._mapping) if row else None

    async def get(self, request_id: int) -> StoredRequest | None:
        row = (
            await self._session.execute(select(requests).where(requests.c.id == request_id))
        ).first()
        return StoredRequest(**row._mapping) if row else None

    async def claim_next(self, stale_after_seconds: int, max_attempts: int) -> StoredRequest | None:
        """Take the oldest queued request, or a running one whose worker went silent.

        SKIP LOCKED lets several workers claim in parallel without waiting
        on each other. Times come from the database clock, one source for
        every worker. A request that keeps dying stops being retried after
        ``max_attempts``.
        """
        candidate = (
            select(requests.c.id)
            .where(
                requests.c.attempts < max_attempts,
                (requests.c.status == "queued")
                | (
                    (requests.c.status == "running")
                    & (requests.c.claimed_at < func.now() - timedelta(seconds=stale_after_seconds))
                ),
            )
            .order_by(requests.c.id)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        row = (
            await self._session.execute(
                update(requests)
                .where(requests.c.id == candidate)
                .values(
                    status="running",
                    claimed_at=func.now(),
                    attempts=requests.c.attempts + 1,
                    updated_at=func.now(),
                )
                .returning(requests)
            )
        ).first()
        return StoredRequest(**row._mapping) if row else None

    async def finish(
        self, request_id: int, *, run_id: int | None = None, error: str | None = None
    ) -> None:
        await self._session.execute(
            update(requests)
            .where(requests.c.id == request_id)
            .values(
                status="succeeded" if run_id is not None else "failed",
                backtest_run_id=run_id,
                error=error,
                updated_at=func.now(),
            )
        )
