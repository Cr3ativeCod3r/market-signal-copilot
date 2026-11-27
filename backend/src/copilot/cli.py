"""``copilot`` command-line interface for operators.

copilot universe load
copilot ingest backfill --from 2005-01-01 [--to 2025-12-31] [--tickers AAPL,MSFT]
copilot macro backfill [--from 1990-01-01] [--series VIXCLS,T10Y2Y]
copilot features build --from 2015-01-01 [--to 2025-12-31] [--tickers AAPL,MSFT]
copilot rebuild --from 2015-01-01 [--to 2025-12-31]   (drop + rebuild derived, no network)
copilot snapshot export --from 2015-01-01 [--to 2025-12-31] [--tickers AAPL,MSFT]
copilot backtest run --snapshot <id> [--strategy lgbm|baseline] [--seed 0]
copilot signals generate [--day 2025-03-28]
copilot news backfill --from 2024-11-01 [--to 2025-11-24] [--tickers AAPL,MSFT]
copilot sentiment score                 (needs the ml extra: torch + transformers)
"""

import argparse
import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import httpx
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.adapters.sp500_sources import (
    HISTORY_URL,
    WIKIPEDIA_URL,
    parse_membership_history,
    parse_wikipedia_constituents,
)
from copilot.backtest.run import BacktestConfig
from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import SystemClock
from copilot.infra.db import create_engine, create_session_factory
from copilot.infra.logging import configure_logging
from copilot.infra.settings import Settings, get_settings
from copilot.jobs.fencing import LeaseManager
from copilot.jobs.runner import RunOutcome
from copilot.pipelines.features import FeatureInputs, build_features
from copilot.pipelines.rebuild import rebuild_derived
from copilot.pipelines.signals import SignalConfig, generate_signals
from copilot.repositories.instruments import InstrumentRepository
from copilot.services.backtests import run_or_get
from copilot.services.ingestion import IngestionService
from copilot.services.macro import ingest_macro
from copilot.services.news import ingest_news
from copilot.services.universe import build_universe
from copilot.snapshots.export import export_snapshot
from copilot.wiring import build_macro, build_market_data, build_news

Sessions = async_sessionmaker[AsyncSession]


@asynccontextmanager
async def _infra(
    settings: Settings,
) -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], Redis]]:
    engine = create_engine(settings)
    redis = Redis.from_url(str(settings.redis_url))
    try:
        yield create_session_factory(engine), redis
    finally:
        await engine.dispose()
        await redis.aclose()


async def load_universe(settings: Settings) -> int:
    headers = {"User-Agent": settings.contact_user_agent}
    async with httpx.AsyncClient(headers=headers, timeout=30) as client:
        current = (await client.get(WIKIPEDIA_URL)).raise_for_status().text
        history = (await client.get(HISTORY_URL)).raise_for_status().text
    universe = build_universe(
        parse_wikipedia_constituents(current), parse_membership_history(history)
    )
    async with _infra(settings) as (sessions, _), sessions() as s, s.begin():
        await InstrumentRepository(s).upsert(universe)
    return len(universe)


async def backfill(
    service: IngestionService, symbols: Sequence[str], start: date, end: date
) -> RunOutcome | None:
    """One request per symbol for the whole range, checkpointed in batches."""
    digest = hashlib.sha1(",".join(sorted(symbols)).encode()).hexdigest()[:12]
    key = f"backfill:{start}:{end}:{digest}"
    return await service.ingest(symbols, start, end, partition_key=key)


async def _backfill_command(settings: Settings, start: date, end: date, tickers: list[str]) -> str:
    clock = SystemClock()
    async with _infra(settings) as (sessions, redis):
        if not tickers:
            async with sessions() as s:
                tickers = [i.symbol for i in await InstrumentRepository(s).all()]
        service = IngestionService(
            sessions,
            build_market_data(settings, redis, clock),
            LeaseManager(redis, sessions),
            NyseCalendar(),
            clock,
        )
        outcome = await backfill(service, tickers, start, end)
    return f"backfill {start}..{end} for {len(tickers)} symbols: {outcome}"


async def _macro_command(settings: Settings, start: date, series: list[str]) -> str:
    async with _infra(settings) as (sessions, redis):
        inserted = await ingest_macro(
            sessions, build_macro(settings, redis, SystemClock()), series, start
        )
    return f"macro vintages inserted: {inserted}"


def feature_inputs(settings: Settings) -> FeatureInputs:
    return FeatureInputs(
        settings.macro_series, settings.sentiment_model_version, settings.benchmark_symbol
    )


async def _features_command(settings: Settings, start: date, end: date, tickers: list[str]) -> str:
    async with _infra(settings) as (sessions, _):
        if not tickers:
            async with sessions() as s:
                tickers = [i.symbol for i in await InstrumentRepository(s).all()]
        report = await build_features(
            sessions,
            NyseCalendar(),
            feature_inputs(settings),
            tickers,
            start,
            end,
            knowledge_cutoff=SystemClock().now(),
        )
    return f"features {start}..{end}: {report}"


async def _rebuild_command(settings: Settings, start: date, end: date) -> str:
    async with _infra(settings) as (sessions, _):
        async with sessions() as s:
            tickers = [i.symbol for i in await InstrumentRepository(s).all()]
        report = await rebuild_derived(
            sessions,
            NyseCalendar(),
            feature_inputs(settings),
            tickers,
            start,
            end,
            knowledge_cutoff=SystemClock().now(),
        )
    verdict = "identical" if report.identical else "CHANGED"
    return (
        f"rebuilt {start}..{end}: deleted {report.deleted}, wrote {report.features.inserted} rows; "
        f"digest {report.digest_before[:12]} -> {report.digest_after[:12]} ({verdict})"
    )


async def _snapshot_command(settings: Settings, start: date, end: date, tickers: list[str]) -> str:
    async with _infra(settings) as (sessions, _):
        snapshot_id = await export_snapshot(
            sessions,
            Path(settings.snapshot_dir),
            start,
            end,
            SystemClock().now(),
            settings.benchmark_symbol,
            tickers or None,
        )
    return f"snapshot {snapshot_id} in {settings.snapshot_dir}/{snapshot_id}"


async def _backtest_command(settings: Settings, snapshot_id: str, strategy: str, seed: int) -> str:
    config = BacktestConfig(strategy="baseline" if strategy == "baseline" else "lgbm")
    async with _infra(settings) as (sessions, _):
        outcome = await run_or_get(sessions, Path(settings.snapshot_dir), snapshot_id, config, seed)
    source = "cached" if outcome.cached else "computed"
    metrics = json.dumps(outcome.run.metrics, indent=2, sort_keys=True)
    return f"backtest run {outcome.run.id} ({source}, key {outcome.run.cache_key[:12]})\n{metrics}"


async def _signals_command(settings: Settings, day: date | None) -> str:
    clock = SystemClock()
    day = day or NyseCalendar().last_closed_session(clock.now())
    async with _infra(settings) as (sessions, _):
        report = await generate_signals(
            sessions, day, clock.now(), SignalConfig(benchmark=settings.benchmark_symbol)
        )
    return f"signals {report}"


async def _news_command(settings: Settings, start: date, end: date, tickers: list[str]) -> str:
    async with _infra(settings) as (sessions, redis):
        if not tickers:
            async with sessions() as s:
                tickers = [i.symbol for i in await InstrumentRepository(s).all() if not i.is_etf]
        totals = await ingest_news(
            sessions, build_news(settings, redis, SystemClock()), tickers, start, end
        )
    return f"news {start}..{end} for {len(tickers)} symbols: {totals}"


async def _sentiment_command(settings: Settings) -> str:
    from copilot.adapters.finbert import FinbertTransformers  # heavy: torch
    from copilot.pipelines.sentiment import score_pending_news

    model = FinbertTransformers()
    async with _infra(settings) as (sessions, _):
        scored = await score_pending_news(sessions, model)
    return f"scored {scored} articles with {model.version}"


def _symbols(value: str) -> list[str]:
    return [t.strip().upper() for t in value.split(",") if t.strip()]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="copilot")
    sub = parser.add_subparsers(dest="group", required=True)

    universe = sub.add_parser("universe").add_subparsers(dest="cmd", required=True)
    universe.add_parser("load", help="load S&P 500 members (past and present) and ETFs")

    ingest = sub.add_parser("ingest").add_subparsers(dest="cmd", required=True)
    bf = ingest.add_parser("backfill", help="fetch daily bars for a date range")
    bf.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    bf.add_argument("--to", dest="end", type=date.fromisoformat, default=date.today())
    bf.add_argument(
        "--tickers", type=lambda v: [t.strip().upper() for t in v.split(",")], default=[]
    )

    macro = sub.add_parser("macro").add_subparsers(dest="cmd", required=True)
    mb = macro.add_parser("backfill", help="fetch every vintage of the FRED regime series")
    mb.add_argument("--from", dest="start", type=date.fromisoformat, default=date(1990, 1, 1))
    mb.add_argument("--series", type=_symbols, default=[])

    feats = sub.add_parser("features").add_subparsers(dest="cmd", required=True)
    fb = feats.add_parser("build", help="compute point-in-time features (no network)")
    fb.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    fb.add_argument("--to", dest="end", type=date.fromisoformat, default=None)
    fb.add_argument("--tickers", type=_symbols, default=[])

    rb = sub.add_parser("rebuild", help="drop and rebuild derived data from raw (no network)")
    rb.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    rb.add_argument("--to", dest="end", type=date.fromisoformat, default=None)

    snap = sub.add_parser("snapshot").add_subparsers(dest="cmd", required=True)
    se = snap.add_parser("export", help="freeze features and prices into Parquet")
    se.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    se.add_argument("--to", dest="end", type=date.fromisoformat, default=None)
    se.add_argument("--tickers", type=_symbols, default=[])

    bt = sub.add_parser("backtest").add_subparsers(dest="cmd", required=True)
    br = bt.add_parser("run", help="walk-forward backtest on a snapshot (cached by inputs)")
    br.add_argument("--snapshot", required=True)
    br.add_argument("--strategy", choices=["lgbm", "baseline"], default="lgbm")
    br.add_argument("--seed", type=int, default=0)

    sig = sub.add_parser("signals").add_subparsers(dest="cmd", required=True)
    sg = sig.add_parser("generate", help="score one session from the feature store")
    sg.add_argument("--day", type=date.fromisoformat, default=None)

    news = sub.add_parser("news").add_subparsers(dest="cmd", required=True)
    nb = news.add_parser("backfill", help="fetch company news (Finnhub, Marketaux fallback)")
    nb.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    nb.add_argument("--to", dest="end", type=date.fromisoformat, default=None)
    nb.add_argument("--tickers", type=_symbols, default=[])

    senti = sub.add_parser("sentiment").add_subparsers(dest="cmd", required=True)
    senti.add_parser("score", help="score unscored news with FinBERT")

    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level, json=False)

    if args.group == "universe":
        print(f"loaded {asyncio.run(load_universe(settings))} instruments")
    elif args.group == "ingest":
        end = args.end or SystemClock().now().date()
        print(asyncio.run(_backfill_command(settings, args.start, end, args.tickers)))
    elif args.group == "features":
        end = args.end or SystemClock().now().date()
        print(asyncio.run(_features_command(settings, args.start, end, args.tickers)))
    elif args.group == "rebuild":
        end = args.end or SystemClock().now().date()
        print(asyncio.run(_rebuild_command(settings, args.start, end)))
    elif args.group == "snapshot":
        end = args.end or SystemClock().now().date()
        print(asyncio.run(_snapshot_command(settings, args.start, end, args.tickers)))
    elif args.group == "backtest":
        print(asyncio.run(_backtest_command(settings, args.snapshot, args.strategy, args.seed)))
    elif args.group == "signals":
        print(asyncio.run(_signals_command(settings, args.day)))
    elif args.group == "news":
        end = args.end or SystemClock().now().date()
        print(asyncio.run(_news_command(settings, args.start, end, args.tickers)))
    elif args.group == "sentiment":
        print(asyncio.run(_sentiment_command(settings)))
    elif args.group == "macro":
        series = args.series or settings.macro_series
        print(asyncio.run(_macro_command(settings, args.start, series)))


if __name__ == "__main__":
    main()
