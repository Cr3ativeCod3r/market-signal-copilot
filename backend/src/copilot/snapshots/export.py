"""Export a feature snapshot from the feature store (read-only on the database)."""

from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.features.build import FEATURE_SET_VERSION
from copilot.repositories.features import FeatureReader
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.prices import PriceReader
from copilot.snapshots.store import write_snapshot


class EmptySnapshot(Exception):
    """No features in the requested range: build them first."""


async def export_snapshot(
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    start: date,
    end: date,
    knowledge_cutoff: datetime,
    benchmark: str,
    symbols: Sequence[str] | None = None,
) -> str:
    """Freeze features in ``[start, end]`` and prices up to the cutoff. Returns the snapshot id.

    Prices run past ``end`` (up to the cutoff) so forward-return labels of the
    last sessions can be computed. The benchmark's prices are always included.
    ``in_universe`` marks whether the stock was an S&P 500 member on that
    session, so a backtest picks only from the index as it was then: picking
    from today's members would be look-ahead (they are members because they
    grew).
    ``symbols`` restricts the snapshot to those stocks (default: all with features).
    """
    async with sessions() as s:
        features = await FeatureReader(s).frame(start, end, knowledge_cutoff, symbols=symbols)
        if features.empty:
            raise EmptySnapshot(f"no features between {start} and {end}")
        members = {i.symbol: i for i in await InstrumentRepository(s).all()}
        symbols = sorted({*features["symbol"], benchmark})
        bars = await PriceReader(s).bars_as_of(
            symbols, start, knowledge_cutoff.date(), knowledge_cutoff
        )
    features["in_universe"] = [
        bool(members[sym].in_sp500_on(day)) if sym in members else False
        for sym, day in zip(features["symbol"], features["as_of_date"], strict=True)
    ]
    prices = pd.DataFrame(bars[["symbol", "bar_date", "close", "adj_close"]])
    prices["adj_close"] = prices["adj_close"].fillna(prices["close"])
    manifest = {
        "feature_set_version": FEATURE_SET_VERSION,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "knowledge_cutoff": knowledge_cutoff.isoformat(),
        "benchmark": benchmark,
        "symbols": len(symbols),
    }
    return write_snapshot(root, features, prices, manifest)
