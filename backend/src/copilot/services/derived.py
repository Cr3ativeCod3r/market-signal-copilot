"""Daily derived-data job: features, then signals, for the latest closed session.

Runs after ingestion. One partition per session, held under a lease and
checkpointed per step, like ingestion. Unlike raw ingestion, the writes
here need no fence check: feature rows are versioned and deduplicated,
and signals only move to newer feature versions, so a zombie that
outlives its lease can't overwrite newer results. The feature step also
recomputes the previous session, so data that arrived late for it (a
straggler) produces a corrected feature version and a refreshed signal.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.calendar import NyseCalendar
from copilot.jobs.fencing import LeaseManager
from copilot.jobs.runner import JobContext, JobRunner, RunOutcome, Step
from copilot.pipelines.features import FeatureInputs, build_features
from copilot.pipelines.signals import SignalConfig, generate_signals
from copilot.ports.clock import Clock
from copilot.repositories.dashboard import refresh_dashboard
from copilot.repositories.outbox import Outbox

log = structlog.get_logger()

PIPELINE = "daily_derived"
SIGNALS_UPDATED = "signals_updated"
"""Outbox event: a new set of signals is visible on the dashboard."""


@dataclass(frozen=True, slots=True)
class DailyDerived:
    sessions: async_sessionmaker[AsyncSession]
    leases: LeaseManager
    calendar: NyseCalendar
    clock: Clock
    inputs: FeatureInputs
    signal_config: SignalConfig

    async def run(self, symbols: Sequence[str]) -> RunOutcome | None:
        now = self.clock.now()
        day = self.calendar.last_closed_session(now)
        start = self.calendar.sessions(day - timedelta(days=10), day)[-2]
        lease = await self.leases.acquire(PIPELINE, day.isoformat(), ttl_seconds=30 * 60)
        if lease is None:
            log.info("derived_partition_busy", day=str(day))
            return None

        async def features_step(ctx: JobContext) -> None:
            report = await build_features(
                self.sessions, self.calendar, self.inputs, symbols, start, day, now
            )
            ctx.state["features"] = report.inserted

        async def signals_step(ctx: JobContext) -> None:
            for session in (start, day):
                report = await generate_signals(self.sessions, session, now, self.signal_config)
                ctx.state[f"signals-{session}"] = report.written

        async def dashboard_step(ctx: JobContext) -> None:
            # One transaction: the event exists if and only if the new view committed.
            async with self.sessions() as s, s.begin():
                await refresh_dashboard(s)
                await Outbox(s).add(SIGNALS_UPDATED, {"as_of_date": day.isoformat()})

        try:
            return await JobRunner(self.sessions).run(
                PIPELINE,
                day.isoformat(),
                [
                    Step("features", features_step),
                    Step("signals", signals_step),
                    Step("dashboard", dashboard_step),
                ],
                fencing_token=lease.token,
            )
        finally:
            await self.leases.release(lease)
