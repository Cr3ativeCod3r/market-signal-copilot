"""The dashboard view must equal what the base tables say, before and after a refresh."""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.features.build import FeatureRow
from copilot.infra.db import create_session_factory
from copilot.infra.tables import features, instruments, price_bars, signals
from copilot.repositories.dashboard import refresh_dashboard
from copilot.repositories.features import FeatureWriter
from copilot.repositories.signals import SignalWriter
from tests.integration.seed import seed_bars, seed_instruments

K = datetime(2025, 4, 2, tzinfo=UTC)
SYMBOLS = ["DSA", "DSB"]


def signal(instrument_id: int, day: date, model: str, score: float) -> dict[str, Any]:
    return {
        "instrument_id": instrument_id,
        "as_of_date": day,
        "model_version": model,
        "direction": "long" if score > 0 else "avoid",
        "score": score,
        "prob": None,
        "incomplete": False,
        "feature_version": 1,
        "input_snapshot_id": "x",
        "pipeline_version": "signals@1",
        "knowledge_cutoff": K,
    }


async def expected_from_base_tables(engine: AsyncEngine, ids: list[int]) -> set[tuple[Any, ...]]:
    """Recompute the view's content with plain per-row queries."""
    result = set()
    async with engine.connect() as conn:
        for instrument_id in ids:
            models = (
                await conn.execute(
                    select(signals.c.model_version)
                    .where(signals.c.instrument_id == instrument_id)
                    .distinct()
                )
            ).scalars()
            for model in list(models):
                newest = (
                    await conn.execute(
                        select(signals)
                        .where(
                            signals.c.instrument_id == instrument_id,
                            signals.c.model_version == model,
                        )
                        .order_by(signals.c.as_of_date.desc())
                        .limit(1)
                    )
                ).one()
                values = (
                    await conn.execute(
                        select(features.c["values"]).where(
                            features.c.instrument_id == instrument_id,
                            features.c.as_of_date == newest.as_of_date,
                            features.c.version == newest.feature_version,
                        )
                    )
                ).scalar_one()
                last_bar = (
                    await conn.execute(
                        select(func.max(price_bars.c.bar_date)).where(
                            price_bars.c.instrument_id == instrument_id
                        )
                    )
                ).scalar_one()
                symbol = (
                    await conn.execute(
                        select(instruments.c.symbol).where(instruments.c.id == instrument_id)
                    )
                ).scalar_one()
                result.add(
                    (symbol, model, newest.as_of_date, newest.score, values["rsi_14"], last_bar)
                )
    return result


async def dashboard(engine: AsyncEngine, ids: list[int]) -> set[tuple[Any, ...]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("""
                SELECT symbol, model_version, as_of_date, score, rsi_14, last_bar_date
                FROM derived.signal_dashboard WHERE instrument_id = ANY(:ids)
            """),
            {"ids": ids},
        )
        return {tuple(r) for r in rows}


async def test_view_matches_base_tables_after_each_refresh(engine: AsyncEngine) -> None:
    ids_by_symbol = await seed_instruments(engine, SYMBOLS)
    ids = list(ids_by_symbol.values())
    await seed_bars(engine, ids_by_symbol, date(2025, 3, 3), date(2025, 3, 7), K)
    sessions = create_session_factory(engine)
    days = [date(2025, 3, 5), date(2025, 3, 6)]
    rows = [
        FeatureRow(sym, day, {"rsi_14": 40.0 + i + j, "mom_12_1": 0.1})
        for i, sym in enumerate(SYMBOLS)
        for j, day in enumerate(days)
    ]
    async with sessions() as s, s.begin():
        await FeatureWriter(s).write(
            rows, ids_by_symbol, input_snapshot_ids=dict.fromkeys(SYMBOLS, "x"), knowledge_cutoff=K
        )
        await SignalWriter(s).write(
            [signal(i, days[0], m, 0.5) for i in ids for m in ("baseline@1", "lgbm@1")]
        )
        await refresh_dashboard(s)

    first = await dashboard(engine, ids)
    assert first == await expected_from_base_tables(engine, ids)
    assert len(first) == 4

    async with sessions() as s, s.begin():  # a newer session arrives for one model
        await SignalWriter(s).write([signal(i, days[1], "lgbm@1", -0.3) for i in ids])
    assert await dashboard(engine, ids) == first  # stale until refreshed: it's a cache
    async with sessions() as s, s.begin():
        await refresh_dashboard(s)

    second = await dashboard(engine, ids)
    assert second == await expected_from_base_tables(engine, ids)
    assert {r[2] for r in second if r[1] == "lgbm@1"} == {days[1]}
