"""Daily price ingestion: fetch → validate → store, per trading session.

One partition = one (pipeline, session date). The partition is guarded by
a lease with a fencing token (no two workers write the same session) and
split into symbol batches that are checkpointed, so a crash resumes at
the next batch. Every write is idempotent, so a resumed batch is safe.
"""

from collections.abc import Sequence
from datetime import date

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.calendar import NyseCalendar
from copilot.ingestion.writer import BarWriter
from copilot.jobs.fencing import LeaseManager, check_fence
from copilot.jobs.runner import JobContext, JobRunner, RunOutcome, Step
from copilot.ports.clock import Clock
from copilot.ports.errors import ProviderError
from copilot.ports.market_data import MarketDataProvider
from copilot.repositories.instruments import InstrumentRepository

log = structlog.get_logger()

PIPELINE = "eod_prices"
BATCH_SIZE = 25


class IngestionService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        provider: MarketDataProvider,
        leases: LeaseManager,
        calendar: NyseCalendar,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._provider = provider
        self._leases = leases
        self._calendar = calendar
        self._clock = clock

    def due_session(self) -> date:
        """The latest session that has closed, the one we should have by now."""
        return self._calendar.last_closed_session(self._clock.now())

    async def ingest(
        self, symbols: Sequence[str], start: date, end: date, *, partition_key: str
    ) -> RunOutcome | None:
        """Fetch and store bars for ``symbols`` over ``[start, end]``.

        Returns ``None`` if another worker holds the partition.
        """
        lease = await self._leases.acquire(PIPELINE, partition_key, ttl_seconds=30 * 60)
        if lease is None:
            log.info("ingest_partition_busy", partition=partition_key)
            return None

        async with self._sessions() as s:
            ids = await InstrumentRepository(s).ids_by_symbol()
        today = self._clock.now().date()

        def batch_step(batch: Sequence[str], index: int) -> Step:
            async def run(ctx: JobContext) -> None:
                stats = {"inserted": 0, "revised": 0, "quarantined": 0, "failed": 0}
                for symbol in batch:
                    try:
                        result = await self._provider.fetch_daily(symbol, start, end)
                    except ProviderError as exc:
                        stats["failed"] += 1
                        log.warning("ingest_symbol_failed", symbol=symbol, error=str(exc))
                        continue
                    async with self._sessions() as s, s.begin():
                        await check_fence(s, lease)
                        report = await BarWriter(s, self._calendar).write(result, ids, today)
                    stats["inserted"] += report.inserted
                    stats["revised"] += report.revised
                    stats["quarantined"] += report.quarantined
                ctx.state[f"batch-{index}"] = stats

            return Step(f"batch-{index}", run)

        known = [s for s in symbols if s in ids]
        if unknown := sorted(set(symbols) - set(ids)):
            log.warning("ingest_unknown_symbols", count=len(unknown), sample=unknown[:10])
        batches = [known[i : i + BATCH_SIZE] for i in range(0, len(known), BATCH_SIZE)]
        steps = [batch_step(b, i) for i, b in enumerate(batches)]
        try:
            return await JobRunner(self._sessions).run(
                PIPELINE, partition_key, steps, fencing_token=lease.token
            )
        finally:
            await self._leases.release(lease)

    async def ingest_due_session(self, symbols: Sequence[str]) -> RunOutcome | None:
        day = self.due_session()
        return await self.ingest(symbols, day, day, partition_key=day.isoformat())
