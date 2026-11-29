import json
from typing import Any

import httpx
import pytest
import respx

from copilot.adapters.fake_llm import FakeLLM
from copilot.adapters.ollama import build_ollama, messages
from copilot.ports.errors import (
    ProviderDataInvalid,
    ProviderNotFound,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from copilot.ports.llm import (
    AssistantTurn,
    Conversation,
    LLMProvider,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolResult,
    ToolResults,
    ToolSpec,
    UserMessage,
)

BASE = "http://ollama.test"
URL = f"{BASE}/api/chat"
TOOL = ToolSpec(
    "get_signal",
    "Latest signal for a ticker.",
    {
        "type": "object",
        "properties": {"symbol": {"type": "string"}},
        "required": ["symbol"],
        "additionalProperties": False,
    },
)
QUESTION = Conversation("Explain signals.").add(UserMessage("Why is AAPL long?"))


def provider(model: str = "qwen3:8b", think: bool | None = False) -> LLMProvider:
    return build_ollama(
        BASE,
        model=model,
        max_tokens=512,
        context_tokens=8_192,
        temperature=0.0,
        timeout=5.0,
        think=think,
    )


def ndjson(*chunks: dict[str, Any]) -> httpx.Response:
    body = "\n".join(json.dumps(c) for c in chunks) + "\n"
    return httpx.Response(200, content=body.encode())


def done(reason: str = "stop", **extra: Any) -> dict[str, Any]:
    return {
        "model": "qwen3:8b",
        "message": {"role": "assistant", "content": ""},
        "done": True,
        "done_reason": reason,
        "prompt_eval_count": 120,
        "eval_count": 30,
        **extra,
    }


async def collect(llm: LLMProvider, **kwargs: Any) -> list[StreamEvent]:
    return [e async for e in llm.stream(QUESTION, [TOOL], **kwargs)]


@respx.mock
async def test_streams_text_then_one_final_turn() -> None:
    respx.post(URL).mock(
        return_value=ndjson(
            {"message": {"role": "assistant", "content": "AAPL "}, "done": False},
            {"message": {"role": "assistant", "content": "is long."}, "done": False},
            done(),
        )
    )

    events = await collect(provider())

    assert events[:2] == [TextDelta("AAPL "), TextDelta("is long.")]
    turn = events[-1]
    assert isinstance(turn, AssistantTurn)
    assert (turn.text, turn.stop_reason, turn.tool_calls) == ("AAPL is long.", "end_turn", ())
    assert (turn.input_tokens, turn.output_tokens) == (120, 30)


@respx.mock
async def test_request_sets_context_window_tools_and_schema() -> None:
    route = respx.post(URL).mock(return_value=ndjson(done()))
    schema = {"type": "object", "properties": {"thesis": {"type": "string"}}}

    await collect(provider(), output_schema=schema)

    body = json.loads(route.calls.last.request.content)
    assert body["options"] == {"num_predict": 512, "num_ctx": 8_192, "temperature": 0.0}
    assert body["tools"][0]["function"]["name"] == "get_signal"
    assert body["format"] == schema
    assert body["think"] is False
    assert body["messages"][0] == {"role": "system", "content": "Explain signals."}


@respx.mock
async def test_think_is_omitted_when_unset() -> None:
    route = respx.post(URL).mock(return_value=ndjson(done()))

    await collect(provider(think=None))

    assert "think" not in json.loads(route.calls.last.request.content)


@respx.mock
async def test_tool_calls_get_ids_and_results_go_back_by_name() -> None:
    respx.post(URL).mock(
        return_value=ndjson(
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "get_signal", "arguments": {"symbol": "AAPL"}}},
                        {"function": {"name": "get_signal", "arguments": '{"symbol": "MSFT"}'}},
                    ],
                },
                "done": False,
            },
            done(),
        )
    )

    turn = (await collect(provider()))[-1]

    assert isinstance(turn, AssistantTurn)
    assert turn.stop_reason == "tool_use"
    assert turn.tool_calls == (
        ToolCall("call_0", "get_signal", {"symbol": "AAPL"}),
        ToolCall("call_1", "get_signal", {"symbol": "MSFT"}),
    )
    follow_up = QUESTION.add(turn, ToolResults((ToolResult("call_1", "timeout", is_error=True),)))
    sent = messages(follow_up)
    assert sent[2]["tool_calls"][0]["function"]["name"] == "get_signal"  # replayed as received
    assert sent[3] == {"role": "tool", "tool_name": "get_signal", "content": "ERROR: timeout"}


def test_result_without_a_matching_call_is_a_bug() -> None:
    orphan = QUESTION.add(ToolResults((ToolResult("call_9", "{}"),)))

    with pytest.raises(ValueError, match="call_9"):
        messages(orphan)


@respx.mock
async def test_length_stop_maps_to_max_tokens() -> None:
    respx.post(URL).mock(return_value=ndjson(done("length")))

    turn = (await collect(provider()))[-1]

    assert isinstance(turn, AssistantTurn)
    assert turn.stop_reason == "max_tokens"


@respx.mock
@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(404, json={"error": "model not found"}), ProviderNotFound),
        (httpx.Response(429, headers={"Retry-After": "3"}), ProviderRateLimited),
        (httpx.Response(500, json={"error": "boom"}), ProviderUnavailable),
        (ndjson({"error": "out of memory"}), ProviderUnavailable),
        (httpx.Response(200, content=b"not json\n"), ProviderDataInvalid),
        (ndjson({"message": {"content": "cut"}, "done": False}), ProviderUnavailable),
    ],
)
async def test_failures_are_typed(response: httpx.Response, error: type[Exception]) -> None:
    respx.post(URL).mock(return_value=response)

    with pytest.raises(error):
        await collect(provider())


@respx.mock
async def test_timeout_and_connection_errors_are_typed() -> None:
    respx.post(URL).mock(side_effect=[httpx.ReadTimeout("slow"), httpx.ConnectError("refused")])
    llm = provider()

    with pytest.raises(ProviderTimeout):
        await collect(llm)
    with pytest.raises(ProviderUnavailable, match="Ollama running"):
        await collect(llm)


@respx.mock
async def test_malformed_tool_call_is_rejected() -> None:
    bad = {"message": {"content": "", "tool_calls": [{"function": {"arguments": {}}}]}}
    respx.post(URL).mock(return_value=ndjson({**bad, "done": False}, done()))

    with pytest.raises(ProviderDataInvalid):
        await collect(provider())


async def test_fake_replays_script_and_records_calls() -> None:
    final = AssistantTurn("Long because momentum is 0.42.", (), "end_turn")
    fake = FakeLLM([final], chunk_size=10)

    events = await collect(fake)

    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == final.text
    assert events[-1] == final
    assert fake.calls[0].tools == (TOOL,)


async def test_fake_raises_scripted_errors_and_detects_extra_turns() -> None:
    fake = FakeLLM([ProviderTimeout("fake", "slow")])

    with pytest.raises(ProviderTimeout):
        await collect(fake)
    with pytest.raises(AssertionError, match="exhausted"):
        await collect(fake)


@respx.mock
async def test_turn_cap_overrides_the_default_output_limit() -> None:
    route = respx.post(URL).mock(return_value=ndjson(done()))

    await collect(provider(), max_tokens=64)

    assert json.loads(route.calls.last.request.content)["options"]["num_predict"] == 64
