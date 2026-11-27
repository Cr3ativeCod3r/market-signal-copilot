"""Build point-in-time features into derived.features (DDIA ch. 1, 12).

The pipeline reads raw data only through the as-of readers, with one
knowledge cutoff K for the whole run (recorded on every row), then
assembles rows per session with ``copilot.features.build``. It makes no
network calls, so derived.features can always be rebuilt from raw.
"""

import hashlib
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.domain.calendar import NyseCalendar
from copilot.domain.macro import FED_FUNDS_LOOKBACK, regime_timeline
from copilot.features.build import (
    SENTIMENT_LOOKBACK,
    FeatureRow,
    build_rows,
    input_snapshot_id,
)
from copilot.repositories.features import FeatureWriter
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.macro import MacroReader, facts_digest
from copilot.repositories.news import NewsReader
from copilot.repositories.prices import PriceReader

log = structlog.get_logger()

PRICE_LOOKBACK = timedelta(days=400)
"""Calendar days of bars before ``start``: covers the 253-session indicator window."""
MACRO_LOOKBACK = FED_FUNDS_LOOKBACK + timedelta(days=30)


@dataclass(frozen=True, slots=True)
class FeatureBuildReport:
    symbols: int
    rows: int
    inserted: int
    """New rows, including corrected versions of earlier ones."""


@dataclass(frozen=True, slots=True)
class FeatureInputs:
    """Where the pipeline's inputs come from (configuration, not data)."""

    macro_series: Sequence[str]
    sentiment_model_version: str
    benchmark: str = "SPY"


@dataclass(frozen=True, slots=True)
class SymbolFeatures:
    symbol: str
    rows: list[FeatureRow]
    input_snapshot_id: str


async def iter_features(
    sessions: async_sessionmaker[AsyncSession],
    calendar: NyseCalendar,
    inputs: FeatureInputs,
    symbols: Sequence[str],
    start: date,
    end: date,
    knowledge_cutoff: datetime,
) -> AsyncIterator[SymbolFeatures]:
    """Compute features symbol by symbol. Reads only, writes nothing.

    Sessions that haven't closed by ``knowledge_cutoff`` are skipped.
    """
    if knowledge_cutoff.tzinfo is None:
        raise ValueError("knowledge_cutoff must be timezone-aware")
    closes = {d: calendar.session_close(d) for d in calendar.sessions(start, end)}
    closes = {d: c for d, c in closes.items() if c <= knowledge_cutoff}
    if not closes:
        return

    async with sessions() as s:
        ids = await InstrumentRepository(s).ids_by_symbol()
        macro = await MacroReader(s).facts_known_by(
            inputs.macro_series, start - MACRO_LOOKBACK, knowledge_cutoff
        )
        watermark = await NewsReader(s).watermark(inputs.sentiment_model_version, knowledge_cutoff)
    regimes = dict(
        zip(closes, regime_timeline(macro, list(closes.values()), knowledge_cutoff), strict=True)
    )
    async with sessions() as s:
        bench = await PriceReader(s).bars_as_of(
            [inputs.benchmark], start - PRICE_LOOKBACK, end, knowledge_cutoff
        )
    market = pd.Series(
        bench["adj_close"].fillna(bench["close"]).to_numpy(), index=list(bench["bar_date"])
    )
    context_id = facts_digest(macro) + hashlib.sha256(market.to_numpy().tobytes()).hexdigest()[:16]

    for symbol in (s for s in symbols if s in ids):
        async with sessions() as s:
            bars = await PriceReader(s).bars_as_of(
                [symbol], start - PRICE_LOOKBACK, end, knowledge_cutoff
            )
            articles = await NewsReader(s).scored_as_of(
                symbol,
                since=min(closes.values()) - SENTIMENT_LOOKBACK,
                as_of=knowledge_cutoff,
                model_version=inputs.sentiment_model_version,
            )
        bars = bars.drop(columns=["symbol", "source", "known_at"])
        yield SymbolFeatures(
            symbol,
            build_rows(
                symbol, bars, closes, articles, regimes, knowledge_cutoff, watermark, market
            ),
            input_snapshot_id(bars, articles, context_id),
        )


async def build_features(
    sessions: async_sessionmaker[AsyncSession],
    calendar: NyseCalendar,
    inputs: FeatureInputs,
    symbols: Sequence[str],
    start: date,
    end: date,
    knowledge_cutoff: datetime,
) -> FeatureBuildReport:
    """Compute and store features for ``symbols`` on every session in ``[start, end]``."""
    async with sessions() as s:
        ids = await InstrumentRepository(s).ids_by_symbol()
    count = rows = inserted = 0
    async for item in iter_features(
        sessions, calendar, inputs, symbols, start, end, knowledge_cutoff
    ):
        async with sessions() as s, s.begin():
            inserted += await FeatureWriter(s).write(
                item.rows,
                ids,
                input_snapshot_ids={item.symbol: item.input_snapshot_id},
                knowledge_cutoff=knowledge_cutoff,
            )
        count += 1
        rows += len(item.rows)
    log.info("features_built", symbols=count, rows=rows, inserted=inserted)
    return FeatureBuildReport(count, rows, inserted)
