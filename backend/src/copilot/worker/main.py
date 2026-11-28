"""ARQ worker: scheduled ingestion, then features and signals.

The cron fires every 30 minutes. Whether there is work is decided by the
NYSE calendar (last closed session), not by the cron expression, so
holidays, early closes and DST need no special cron rules. A session
that already succeeded is skipped by the job runner, so frequent firing
costs one cheap query.
"""

from pathlib import Path
from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings
from redis.asyncio import Redis

from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import SystemClock
from copilot.infra.db import create_engine, create_session_factory
from copilot.infra.logging import configure_logging
from copilot.infra.settings import get_settings
from copilot.jobs.fencing import LeaseManager
from copilot.pipelines.features import FeatureInputs
from copilot.pipelines.signals import SignalConfig
from copilot.repositories.instruments import InstrumentRepository
from copilot.services.backtest_requests import run_next
from copilot.services.derived import DailyDerived
from copilot.services.ingestion import IngestionService
from copilot.wiring import build_market_data


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    redis = Redis.from_url(str(settings.redis_url))
    clock = SystemClock()
    sessions = create_session_factory(engine)
    ctx.update(
        engine=engine,
        redis_client=redis,
        sessions=sessions,
        derived=DailyDerived(
            sessions,
            LeaseManager(redis, sessions),
            NyseCalendar(),
            clock,
            FeatureInputs(
                settings.macro_series, settings.sentiment_model_version, settings.benchmark_symbol
            ),
            SignalConfig(benchmark=settings.benchmark_symbol),
        ),
        ingestion=IngestionService(
            sessions,
            build_market_data(settings, redis, clock),
            LeaseManager(redis, sessions),
            NyseCalendar(),
            clock,
        ),
    )


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["engine"].dispose()
    await ctx["redis_client"].aclose()


async def ingest_latest_session(ctx: dict[str, Any]) -> str:
    async with ctx["sessions"]() as s:
        universe = await InstrumentRepository(s).all()
    day = ctx["ingestion"].due_session()
    symbols = [i.symbol for i in universe if i.is_etf or i.in_sp500_on(day)]
    outcome = await ctx["ingestion"].ingest_due_session(symbols)
    return f"{day}: {outcome}"


async def build_latest_derived(ctx: dict[str, Any]) -> str:
    """Features and signals for the latest closed session (skipped once it succeeded)."""
    async with ctx["sessions"]() as s:
        universe = await InstrumentRepository(s).all()
    outcome = await ctx["derived"].run([i.symbol for i in universe])
    return f"derived: {outcome}"


async def run_backtest_requests(ctx: dict[str, Any]) -> str:
    """Drain the backtest queue, stopping at the first failure.

    A failure is recorded on its request. Stopping (rather than moving on)
    keeps a broken dependency, such as the database, from spinning this
    loop; the next minute's tick picks up the rest.
    """
    settings = get_settings()
    done = failed = 0
    while True:
        try:
            finished = await run_next(
                ctx["sessions"],
                Path(settings.snapshot_dir),
                stale_after_seconds=settings.backtest_claim_timeout_seconds,
                max_attempts=settings.backtest_max_attempts,
            )
        except Exception:  # recorded as failed on the request; the next tick goes on
            failed += 1
            finished = None
        if finished is None:
            return f"backtests: {done} succeeded, {failed} failed"
        done += 1


class WorkerSettings:
    functions: ClassVar = [ingest_latest_session, build_latest_derived, run_backtest_requests]
    cron_jobs: ClassVar = [
        cron(ingest_latest_session, minute={0, 30}, run_at_startup=True),
        cron(build_latest_derived, minute={15, 45}),
        cron(run_backtest_requests, minute=set(range(60)), unique=True),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(str(get_settings().redis_url))
    max_jobs = 2
    job_timeout = 60 * 60
