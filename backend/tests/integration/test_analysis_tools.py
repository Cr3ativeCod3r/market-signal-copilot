import dataclasses
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.features.build import FeatureRow
from copilot.infra.clock import FixedClock
from copilot.infra.db import create_session_factory
from copilot.ports.llm import ToolCall
from copilot.repositories.backtests import BacktestRepository
from copilot.repositories.dashboard import refresh_dashboard
from copilot.repositories.features import FeatureWriter
from copilot.repositories.signals import SignalWriter
from copilot.services.analysis_tools import (
    BacktestFacts,
    NewsFacts,
    RiskFacts,
    SignalFacts,
    ToolContext,
    run_tool,
)
from tests.integration.seed import MODEL as SENTIMENT_MODEL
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


@pytest.fixture
async def ctx(engine: AsyncEngine) -> Any:
    ids = await seed_instruments(engine, ["TOOLA", "TOOLN"])
    sessions = create_session_factory(engine)
    async with sessions() as s:
        seeded = await BacktestRepository(s).by_key(RUN_KEY) is not None
    if not seeded:  # the database is shared by the session: seed once
        await _seed(engine, ids)
    async with sessions() as session:
        yield ToolContext(
            session=session,
            clock=FixedClock(NOW),
            calendar=NyseCalendar(),
            signal_model=SIGNAL_MODEL,
            sentiment_model=SENTIMENT_MODEL,
            news_days=7,
            max_headlines=1,
        )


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


async def call(ctx: ToolContext, name: str, **args: Any) -> Any:
    outcome = await run_tool(ctx, ToolCall("call_0", name, args))
    assert not outcome.result.is_error, outcome.result.content
    assert json.loads(outcome.result.content) == json.loads(outcome.data.model_dump_json())  # type: ignore[union-attr]
    return outcome.data


async def test_get_signal_reads_the_newest_session(ctx: ToolContext) -> None:
    facts = await call(ctx, "get_signal", symbol="toola")

    assert isinstance(facts, SignalFacts)
    assert (facts.as_of_date, facts.score, facts.direction) == (DAY, 0.7, "long")
    assert (facts.signal_status, facts.signal_sessions_behind) == ("delayed", 1)  # Friday closed
    assert facts.prob == 0.5312  # rounded so the model can quote it exactly


async def test_get_risk_returns_size_and_stop(ctx: ToolContext) -> None:
    facts = await call(ctx, "get_risk", symbol="TOOLA")

    assert isinstance(facts, RiskFacts)
    assert (facts.weight, facts.var_1d, facts.cvar_1d) == (0.02, 0.031, 0.047)
    assert (facts.stop_price, facts.vol_forecast) == (90.13, 0.2512)


async def test_get_news_is_point_in_time_and_aggregated(ctx: ToolContext) -> None:
    facts = await call(ctx, "get_news", symbol="TOOLA")

    assert isinstance(facts, NewsFacts)
    assert facts.article_count == 2  # the 20-day-old and the not-yet-known ones are out
    assert (facts.positive_count, facts.negative_count) == (1, 1)
    assert facts.mean_sentiment == 0.2
    assert [h.title for h in facts.headlines] == ["toola-up"]  # newest first, capped at 1

    wider = await call(ctx, "get_news", symbol="TOOLA", days=30)
    assert wider.article_count == 3


async def test_get_backtest_reads_a_run_by_id(ctx: ToolContext) -> None:
    run = await BacktestRepository(ctx.session).by_key(RUN_KEY)
    assert run is not None

    facts = await call(ctx, "get_backtest", run_id=run.id)

    assert isinstance(facts, BacktestFacts)
    assert facts.strategy == STRATEGY
    assert facts.strategy_after_costs == {"cagr": 0.0412, "sharpe": 0.61, "sessions": 500}
    assert (facts.benchmark_symbol, facts.excess_cagr) == ("SPY", -0.0488)


@pytest.mark.parametrize(
    ("name", "args", "message"),
    [
        ("get_signal", {"symbol": "TOOLN"}, "No signal for TOOLN"),
        ("get_risk", {"symbol": "NOPE"}, "No signal for NOPE"),
        ("get_news", {"symbol": "NOPE"}, "Unknown symbol NOPE"),
        ("get_backtest", {"run_id": 999_999_999}, "No backtest run 999999999"),
    ],
)
async def test_missing_data_is_an_error_the_model_can_read(
    ctx: ToolContext, name: str, args: dict[str, Any], message: str
) -> None:
    outcome = await run_tool(ctx, ToolCall("call_0", name, args))

    assert outcome.result.is_error
    assert message in outcome.result.content


async def test_session_is_read_only(ctx: ToolContext) -> None:
    session: AsyncSession = ctx.session
    await call(ctx, "get_signal", symbol="TOOLA")

    assert not session.new
    assert not session.dirty


async def test_get_backtest_defaults_to_the_newest_run_of_a_strategy(
    ctx: ToolContext, engine: AsyncEngine
) -> None:
    async with create_session_factory(engine)() as s, s.begin():
        newest = await BacktestRepository(s).add(
            cache_key=f"tooltest-{uuid.uuid4()}",
            snapshot_id="0123456789abcdef",
            config={"strategy": "lgbm", "top_n": 5},
            code_version="bt@test",
            seed=0,
            metrics={"rank_ic": -0.085},
        )

    facts = await call(ctx, "get_backtest", strategy="lgbm")

    assert (facts.run_id, facts.rank_ic) == (newest.id, -0.085)


async def test_an_old_signal_is_reported_as_stale(ctx: ToolContext) -> None:
    later = dataclasses.replace(ctx, clock=FixedClock(NOW + timedelta(days=30)))

    facts = await call(later, "get_risk", symbol="TOOLA")

    assert facts.signal_status == "stale"
    assert facts.signal_sessions_behind == 20  # 30 calendar days, Memorial Day closed
