"""Persistence for backtest runs (derived.backtest_runs)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.infra.tables import backtest_runs


@dataclass(frozen=True, slots=True)
class StoredRun:
    id: int
    cache_key: str
    snapshot_id: str
    config: dict[str, Any]
    code_version: str
    seed: int
    metrics: dict[str, Any]
    created_at: datetime


class BacktestRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def by_key(self, cache_key: str) -> StoredRun | None:
        row = (
            await self._session.execute(
                select(backtest_runs).where(backtest_runs.c.cache_key == cache_key)
            )
        ).first()
        return StoredRun(**row._mapping) if row else None

    async def get(self, run_id: int) -> StoredRun | None:
        row = (
            await self._session.execute(select(backtest_runs).where(backtest_runs.c.id == run_id))
        ).first()
        return StoredRun(**row._mapping) if row else None

    async def latest(self, strategy: str) -> StoredRun | None:
        """The most recently stored run of ``strategy``."""
        row = (
            await self._session.execute(
                select(backtest_runs)
                .where(backtest_runs.c.config["strategy"].astext == strategy)
                .order_by(backtest_runs.c.created_at.desc(), backtest_runs.c.id.desc())
                .limit(1)
            )
        ).first()
        return StoredRun(**row._mapping) if row else None

    async def add(
        self,
        *,
        cache_key: str,
        snapshot_id: str,
        config: dict[str, Any],
        code_version: str,
        seed: int,
        metrics: dict[str, Any],
    ) -> StoredRun:
        """Insert a run, or return the one already stored under ``cache_key``."""
        await self._session.execute(
            insert(backtest_runs)
            .values(
                cache_key=cache_key,
                snapshot_id=snapshot_id,
                config=config,
                code_version=code_version,
                seed=seed,
                metrics=metrics,
            )
            .on_conflict_do_nothing(index_elements=[backtest_runs.c.cache_key])
        )
        stored = await self.by_key(cache_key)  # ours, or a concurrent writer's
        if stored is None:
            raise RuntimeError(f"backtest run {cache_key} vanished after insert")
        return stored
