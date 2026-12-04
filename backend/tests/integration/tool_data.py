"""Shared data for the analysis tools and explain tests, seeded once per database."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.features.build import FeatureRow
from copilot.infra.db import create_session_factory
from copilot.repositories.backtests import BacktestRepository
from copilot.repositories.dashboard import refresh_dashboard
from copilot.repositories.features import FeatureWriter
from copilot.repositories.signals import SignalWriter
from tests.integration.seed import seed_article, seed_instruments

DAY = date(2025, 5, 15)
K = datetime(2025, 5, 16, tzinfo=UTC)
NOW = datetime(2025, 5, 16, 22, tzinfo=UTC)
SIGNAL_MODEL = "tooltest@1"  # isolates these rows in the shared test database
STRATEGY = "baseline"
RUN_KEY = "tooltest-run"


def signal_row(instrument_id: int, as_of: date, score: float) -> dict[str, Any]:
    return {
        "instrument_id": instrument_id,
        "as_of_date": as_of,
        "model_version": SIGNAL_MODEL,
        "direction": "long",
        "score": score,
        "prob": 0.5312345,
        "incomplete": False,
        "feature_version": 1,
        "input_snapshot_id": "x",
        "pipeline_version": "signals@2",
        "knowledge_cutoff": K,
        "vol_forecast": 0.2512345,
        "vol_source": "model",
        "var_confidence": 0.95,
        "var": 0.031,
        "cvar": 0.047,
        "stop_price": 90.126,
        "stop_distance": 0.1,
        "weight": 0.02,
        "drawdown_at_stop": 0.002,
    }


async def seed_tool_data(engine: AsyncEngine) -> None:
    """Seed TOOLA (signal, risk, news, a backtest) and TOOLN (no signal), once."""
    ids = await seed_instruments(engine, ["TOOLA", "TOOLN"])
    async with create_session_factory(engine)() as s:
        if await BacktestRepository(s).by_key(RUN_KEY) is not None:
            return
    await _seed(engine, ids)


async def _seed(engine: AsyncEngine, ids: dict[str, int]) -> None:
    sessions = create_session_factory(engine)
    days = [DAY - timedelta(days=1), DAY]
    async with sessions() as s, s.begin():
        await FeatureWriter(s).write(
            [FeatureRow("TOOLA", d, {"rsi_14": 61.234, "mom_12_1": 0.18}) for d in days],
            {"TOOLA": ids["TOOLA"]},
            input_snapshot_ids={"TOOLA": "x"},
            knowledge_cutoff=K,
        )
        await SignalWriter(s).write(
            [signal_row(ids["TOOLA"], days[0], 0.1), signal_row(ids["TOOLA"], DAY, 0.7)]
        )
        await refresh_dashboard(s)
        await BacktestRepository(s).add(
            cache_key=RUN_KEY,
            snapshot_id="0123456789abcdef",
            config={"strategy": STRATEGY, "top_n": 5},
            code_version="bt@test",
            seed=0,
            metrics={
                "benchmark_symbol": "SPY",
                "strategy": {"cagr": 0.0412345, "sharpe": 0.61, "sessions": 500},
                "benchmark": {"cagr": 0.09, "sharpe": 0.8, "sessions": 500},
                "excess_cagr": -0.0487655,
                "information_ratio": -0.3,
                "rank_ic": 0.012,
                "oos_start": "2021-01-04",
                "oos_end": "2022-12-30",
            },
        )
        await BacktestRepository(s).add(  # the strategy /explain reads by default
            cache_key=RUN_KEY + "-lgbm",
            snapshot_id="0123456789abcdef",
            config={"strategy": "lgbm", "top_n": 5},
            code_version="bt@test",
            seed=0,
            metrics={"benchmark_symbol": "SPY", "excess_cagr": -0.03, "rank_ic": -0.01},
        )
    aapl = ids["TOOLA"]
    await seed_article(
        engine, aapl, "toola-up", NOW - timedelta(days=1), NOW - timedelta(days=1), 0.8
    )
    await seed_article(
        engine, aapl, "toola-down", NOW - timedelta(days=2), NOW - timedelta(days=2), -0.4
    )
    await seed_article(
        engine, aapl, "toola-old", NOW - timedelta(days=20), NOW - timedelta(days=20), 0.9
    )
    # Published in the window but only fetched after "now": invisible.
    await seed_article(
        engine, aapl, "toola-late", NOW - timedelta(hours=3), NOW + timedelta(hours=1), 0.9
    )
