from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import FixedClock
from copilot.ports.llm import ToolCall
from copilot.services.analysis_tools import TOOLS, ToolContext, run_tool, tool_specs

# Validation runs before any query, so these tests need no database.
CTX = ToolContext(
    session=cast(AsyncSession, None),
    clock=FixedClock(datetime(2025, 5, 16, 22, tzinfo=UTC)),
    calendar=NyseCalendar(),
    signal_model="m@1",
    sentiment_model="s@1",
    news_days=7,
    max_headlines=5,
)


def test_every_tool_has_a_closed_input_schema() -> None:
    names = [s.name for s in tool_specs()]

    assert names == ["get_signal", "get_risk", "get_news", "get_backtest"]
    for spec in tool_specs():
        assert spec.input_schema["type"] == "object"
        assert spec.input_schema["additionalProperties"] is False
        assert spec.description


@pytest.mark.parametrize(
    ("name", "args", "message"),
    [
        ("get_price_target", {"symbol": "AAPL"}, "Unknown tool"),
        ("get_signal", {}, "symbol: Field required"),
        ("get_signal", {"symbol": "AAPL", "model": "x"}, "Extra inputs"),
        ("get_signal", {"symbol": "AAPL; DROP TABLE"}, "symbol"),
        ("get_news", {"symbol": "AAPL", "days": 365}, "days"),
        ("get_backtest", {"strategy": "momentum"}, "strategy"),
    ],
)
async def test_bad_calls_come_back_as_error_results(
    name: str, args: dict[str, Any], message: str
) -> None:
    outcome = await run_tool(CTX, ToolCall("call_0", name, args))

    assert outcome.result.is_error
    assert outcome.result.call_id == "call_0"
    assert message in outcome.result.content
    assert outcome.data is None


def test_symbol_input_is_case_insensitive() -> None:
    args = TOOLS["get_signal"].input_model.model_validate({"symbol": "brk.b"})

    assert args.normalized() == "BRK.B"  # type: ignore[attr-defined]
