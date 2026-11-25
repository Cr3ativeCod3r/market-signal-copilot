"""Run a backtest once per cache key; afterwards serve the stored result."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.backtest.run import CODE_VERSION, BacktestConfig, cache_key, run_backtest
from copilot.repositories.backtests import BacktestRepository, StoredRun
from copilot.snapshots.store import load_snapshot

log = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class BacktestOutcome:
    run: StoredRun
    cached: bool


async def run_or_get(
    sessions: async_sessionmaker[AsyncSession],
    snapshot_root: Path,
    snapshot_id: str,
    config: BacktestConfig,
    seed: int = 0,
) -> BacktestOutcome:
    key = cache_key(snapshot_id, config, CODE_VERSION, seed)
    async with sessions() as s:
        stored = await BacktestRepository(s).by_key(key)
    if stored:
        log.info("backtest_cache_hit", run_id=stored.id, snapshot=snapshot_id)
        return BacktestOutcome(stored, cached=True)

    def compute() -> dict[str, object]:
        snapshot = load_snapshot(snapshot_root, snapshot_id)
        return run_backtest(snapshot, config, seed).metrics()

    metrics = await asyncio.to_thread(compute)  # CPU-bound: keep the event loop free
    async with sessions() as s, s.begin():
        run = await BacktestRepository(s).add(
            cache_key=key,
            snapshot_id=snapshot_id,
            config=config.canonical(),
            code_version=CODE_VERSION,
            seed=seed,
            metrics=metrics,
        )
    log.info("backtest_stored", run_id=run.id, snapshot=snapshot_id)
    return BacktestOutcome(run, cached=False)
