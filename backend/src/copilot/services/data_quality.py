"""The nightly data quality audit (DDIA ch. 13: trust, but verify).

Reads the last ``window_sessions`` of stored bars and runs three checks:

- **missing_session**: an index member without a bar for a session the
  NYSE calendar says was open;
- **price_jump**: an adjusted close moving more than ``max_daily_move``
  in a day, usually an unadjusted split or a bad print;
- **source_divergence**: two sources disagreeing on a close by more than
  ``divergence_threshold``. Sources we stored are compared with each
  other, and a small sample of symbols is re-fetched from a second
  provider and compared with what we stored. The sample is chosen from
  the session date, so a rerun checks the same symbols.

Findings are stored as a run and counted in ``data_quality_issues_total``.
Nothing is corrected automatically: a finding is a prompt to look.
"""

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.calendar import NyseCalendar
from copilot.domain.data_quality import Issue, divergences, missing_sessions, price_jumps
from copilot.infra.metrics import DATA_QUALITY_ISSUES
from copilot.ports.clock import Clock
from copilot.ports.errors import ProviderError
from copilot.ports.market_data import MarketDataProvider
from copilot.repositories.data_quality import DataQualityRepository, StoredBar

log = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class AuditConfig:
    window_sessions: int = 20
    sample_size: int = 10
    divergence_threshold: float = 0.005
    max_daily_move: float = 0.4


@dataclass(frozen=True, slots=True)
class AuditReport:
    run_id: int
    as_of_date: date
    counts: dict[str, int]


def _newest_per_session(bars: list[StoredBar]) -> dict[tuple[str, date], StoredBar]:
    newest: dict[tuple[str, date], StoredBar] = {}
    for bar in bars:
        key = (bar.symbol, bar.bar_date)
        if key not in newest or bar.known_at > newest[key].known_at:
            newest[key] = bar
    return newest


def _stored_divergences(bars: list[StoredBar], threshold: float) -> list[Issue]:
    by_source: dict[str, dict[tuple[str, date], tuple[str, float]]] = defaultdict(dict)
    for bar in bars:
        by_source[bar.source][(bar.symbol, bar.bar_date)] = (bar.source, bar.close)
    sources = sorted(by_source)
    issues = []
    for i, a in enumerate(sources):
        for b in sources[i + 1 :]:
            issues += divergences(by_source[a], by_source[b], threshold)
    return issues


async def audit(
    sessions: async_sessionmaker[AsyncSession],
    calendar: NyseCalendar,
    clock: Clock,
    sample_provider: MarketDataProvider | None,
    config: AuditConfig,
) -> AuditReport:
    day = calendar.last_closed_session(clock.now())
    window = calendar.sessions(day - timedelta(days=config.window_sessions * 2 + 10), day)
    window = window[-config.window_sessions :]
    async with sessions() as s:
        bars = await DataQualityRepository(s).bars(window[0], day)

    newest = _newest_per_session(bars)
    dates: dict[str, set[date]] = defaultdict(set)
    closes: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for (symbol, bar_date), bar in newest.items():
        dates[symbol].add(bar_date)
        closes[symbol].append((bar_date, bar.adj_close if bar.adj_close else bar.close))
    symbols = sorted(dates)

    issues = missing_sessions(dates, window, symbols)
    issues += price_jumps(closes, config.max_daily_move)
    issues += _stored_divergences(bars, config.divergence_threshold)

    sampled: list[str] = []
    failures = 0
    if sample_provider is not None and symbols:
        sampled = sorted(
            random.Random(day.toordinal()).sample(symbols, min(config.sample_size, len(symbols)))
        )
        other: dict[tuple[str, date], tuple[str, float]] = {}
        for symbol in sampled:
            try:
                fetched = await sample_provider.fetch_daily(symbol, window[0], day)
            except ProviderError as exc:
                failures += 1
                log.warning("audit_sample_failed", symbol=symbol, error=str(exc))
                continue
            for fetched_bar in fetched.bars:
                other[(symbol, fetched_bar.bar_date)] = (fetched.source, fetched_bar.close)
        theirs = {o[0] for o in other.values()}
        ours = {
            key: (bar.source, bar.close)
            for key, bar in newest.items()
            if key[0] in sampled and bar.source not in theirs
        }
        issues += divergences(ours, other, config.divergence_threshold)

    # The same finding can come from stored sources and the sample: keep one.
    unique = list({(i.check, i.symbol, i.session): i for i in issues}.values())
    counts = {
        check: sum(1 for i in unique if i.check == check)
        for check in ("missing_session", "price_jump", "source_divergence")
    }
    summary: dict[str, Any] = {
        "window": [window[0].isoformat(), day.isoformat()],
        "symbols": len(symbols),
        "sampled": sampled,
        "sample_failures": failures,
        "counts": counts,
    }
    async with sessions() as s, s.begin():
        run_id = await DataQualityRepository(s).save(day, summary, unique)
    for check, n in counts.items():
        DATA_QUALITY_ISSUES.labels(check).inc(n)
    log.info("data_quality_audit", run_id=run_id, day=str(day), **counts)
    return AuditReport(run_id, day, counts)
