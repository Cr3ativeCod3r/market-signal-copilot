import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.adapters.fake_llm import FakeLLM
from copilot.ports.errors import ProviderError, ProviderTimeout
from copilot.ports.llm import (
    AssistantTurn,
    StreamEvent,
    ToolCall,
    ToolResults,
    UserMessage,
)
from tests.integration.seed import MODEL as SENTIMENT_MODEL
from tests.integration.tool_data import NOW, SIGNAL_MODEL, seed_tool_data

ANSWER = {
    "thesis": "The signal is long with score 0.7 and a calibrated probability of 0.5312.",
    "risks": ["One-day VaR is 3.1% and CVaR 4.7% at 95% confidence."],
    "invalidation": ["A close below the ATR stop at 90.13 voids the signal."],
    "stance": "mixed",
}


def calls(*names: str) -> AssistantTurn:
    return AssistantTurn(
        "",
        tuple(ToolCall(f"call_{i}", n, {"symbol": "TOOLA"}) for i, n in enumerate(names)),
        "tool_use",
    )


def answer(body: Any) -> AssistantTurn:
    text = body if isinstance(body, str) else json.dumps(body)
    return AssistantTurn(text, (), "end_turn")


DONE = AssistantTurn("I have what I need.", (), "end_turn")


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


@pytest.fixture
async def seeded(engine: AsyncEngine) -> None:
    await seed_tool_data(engine)


MODEL_PICKS = {"explain_prefetch_tools": ["get_signal", "get_risk"]}
"""Settings that leave news and backtests for the model to ask for."""


async def post(
    api_factory: Any,
    script: list[AssistantTurn | ProviderError],
    settings: dict[str, Any] | None = None,
    symbol: str = "toola",
    **body: Any,
) -> tuple[Any, FakeLLM]:
    llm = FakeLLM(script)
    app = api_factory(
        NOW,
        llm=llm,
        explain_signal_model=SIGNAL_MODEL,
        sentiment_model_version=SENTIMENT_MODEL,
        **(settings or {}),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        response = await c.post("/v1/explain", json={"symbol": symbol, **body})
    return response, llm


async def test_all_tools_prefetched_then_a_grounded_explanation(
    seeded: None, api_factory: Any
) -> None:
    response, llm = await post(api_factory, [answer(ANSWER)], question="Why?")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[:5] == ["started", "tool", "tool", "tool", "tool"]
    assert set(names[5:-1]) == {"token"}
    assert names[-1] == "explanation"
    assert events[0][1]["disclaimer"].endswith("Not investment advice.")
    tools = [(d["name"], d["ok"], d["by_service"]) for n, d in events if n == "tool"]
    assert tools == [
        ("get_signal", True, True),
        ("get_risk", True, True),
        ("get_news", True, True),
        ("get_backtest", True, True),
    ]
    assert "".join(d["text"] for n, d in events if n == "token") == json.dumps(ANSWER)
    final = events[-1][1]
    assert final["explanation"]["stance"] == "mixed"
    assert final["grounding"] == {"grounded": True, "checked": 6, "ungrounded": []}
    # One model turn: the answer, with every fact already in the prompt.
    (answer_call,) = llm.calls
    assert answer_call.tools == ()
    assert answer_call.output_schema is not None
    prompt = answer_call.conversation.messages[0]
    assert isinstance(prompt, UserMessage)
    assert "0.5312" in prompt.text
    assert "toola-up" in prompt.text  # the news headline


async def test_the_model_may_ask_for_tools_left_out_of_the_prefetch(
    seeded: None, api_factory: Any
) -> None:
    response, llm = await post(api_factory, [calls("get_news"), answer(ANSWER)], MODEL_PICKS)

    events = parse_sse(response.text)
    tools = [(d["name"], d["by_service"]) for n, d in events if n == "tool"]
    assert tools == [("get_signal", True), ("get_risk", True), ("get_news", False)]
    assert events[-1][0] == "explanation"
    gather, answer_call = llm.calls
    assert {t.name for t in gather.tools} == {"get_news", "get_backtest"}
    assert gather.max_tokens == 256
    assert any(isinstance(m, ToolResults) for m in answer_call.conversation.messages)


async def test_model_may_answer_without_extra_tools(seeded: None, api_factory: Any) -> None:
    response, llm = await post(api_factory, [DONE, answer(ANSWER)], MODEL_PICKS)

    events = parse_sse(response.text)
    assert [d["by_service"] for n, d in events if n == "tool"] == [True, True]
    assert events[-1][1]["grounding"]["grounded"] is True
    assert len(llm.calls) == 2


async def test_a_tool_error_is_reported_and_the_run_continues(
    seeded: None, api_factory: Any
) -> None:
    response, _ = await post(api_factory, [answer(ANSWER)], symbol="TOOLN")

    events = parse_sse(response.text)
    signal = next(d for n, d in events if n == "tool" and d["name"] == "get_signal")
    assert signal["ok"] is False
    assert "No signal for TOOLN" in signal["error"]
    assert events[-1][0] == "explanation"


async def test_invented_numbers_are_reported(seeded: None, api_factory: Any) -> None:
    made_up = {**ANSWER, "thesis": "The price should reach 120 within a month, score 0.7."}

    response, _ = await post(api_factory, [answer(made_up)])

    grounding = parse_sse(response.text)[-1][1]["grounding"]
    assert grounding["grounded"] is False
    assert grounding["ungrounded"] == ["120"]


async def test_a_malformed_answer_gets_one_repair(seeded: None, api_factory: Any) -> None:
    response, llm = await post(api_factory, [answer("Sure! The stock is great."), answer(ANSWER)])

    names = [n for n, _ in parse_sse(response.text)]
    assert "retry" in names
    assert names[-1] == "explanation"
    repair = llm.calls[-1].conversation.messages[-1]
    assert isinstance(repair, UserMessage)
    assert "rejected" in repair.text


async def test_two_malformed_answers_fail(seeded: None, api_factory: Any) -> None:
    response, _ = await post(api_factory, [answer("not json"), answer('{"thesis": 1}')])

    name, data = parse_sse(response.text)[-1]
    assert name == "error"
    assert data["code"] == "invalid_output"


async def test_llm_timeout_ends_the_stream_with_a_retryable_error(
    seeded: None, api_factory: Any
) -> None:
    response, _ = await post(api_factory, [ProviderTimeout("fake", "read timed out")])

    events = parse_sse(response.text)
    assert [n for n, _ in events] == ["started", "tool", "tool", "tool", "tool", "error"]
    assert events[-1][1] == {
        "code": "llm_timeout",
        "detail": "The language model failed: read timed out",
        "retryable": True,
    }


async def test_unknown_symbol_is_a_problem_before_any_stream(
    seeded: None, api_factory: Any
) -> None:
    app = api_factory(NOW, llm=FakeLLM([]))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        missing = await c.post("/v1/explain", json={"symbol": "NOPE"})
        invalid = await c.post("/v1/explain", json={"symbol": "AAPL; DROP", "question": "x"})

    assert missing.status_code == 404
    assert missing.headers["content-type"] == "application/problem+json"
    assert invalid.status_code == 422


class GatedLLM(FakeLLM):
    """Holds its first turn until the test opens the gate."""

    def __init__(self, script: list[AssistantTurn | ProviderError]) -> None:
        super().__init__(script)
        self.gate = asyncio.Event()
        self.entered = asyncio.Event()

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[StreamEvent]:
        self.entered.set()
        await self.gate.wait()
        async for event in super().stream(*args, **kwargs):
            yield event


async def test_requests_over_the_cap_are_shed(seeded: None, api_factory: Any) -> None:
    llm = GatedLLM([answer(ANSWER)] * 2)
    app = api_factory(
        NOW,
        llm=llm,
        explain_signal_model=SIGNAL_MODEL,
        sentiment_model_version=SENTIMENT_MODEL,
        explain_max_concurrency=1,
        explain_retry_after_seconds=7,
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        first = asyncio.create_task(c.post("/v1/explain", json={"symbol": "TOOLA"}))
        await asyncio.wait_for(llm.entered.wait(), timeout=5)

        shed = await c.post("/v1/explain", json={"symbol": "TOOLA"})

        llm.gate.set()
        admitted = await first
        after = await c.post("/v1/explain", json={"symbol": "TOOLA"})

    assert shed.status_code == 503
    assert shed.headers["Retry-After"] == "7"
    assert shed.headers["content-type"] == "application/problem+json"
    assert admitted.status_code == 200
    assert parse_sse(admitted.text)[-1][0] == "explanation"
    assert after.status_code == 200  # the slot came back when the stream ended
    assert app.state.explain_slots.in_use == 0
