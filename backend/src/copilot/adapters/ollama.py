"""Ollama adapter for the LLM port: a local model, free to run.

Docs: https://github.com/ollama/ollama/blob/main/docs/api.md (``POST /api/chat``).
The project has no paid LLM API, so explanations come from an open model
served by Ollama on the same machine. The stream is newline-delimited
JSON: chunks carry ``message.content`` pieces and ``message.tool_calls``,
and the last chunk has ``done: true`` with the stop reason and token counts.

Network rules (CLAUDE.md rule 5) applied here:
- an explicit timeout from settings. The read timeout is the longest gap
  between chunks, so it has to cover loading the model on a cold start;
- every failure becomes a typed ``ProviderError``;
- no retries here. Text is already streamed to the client when a turn
  fails, so a blind retry would repeat it. The explain service decides.

Ollama-specific choices:
- ``num_ctx`` is always sent: the server's small default context
  truncates long prompts without an error.
- Tool calls may arrive without ids, so ids are assigned per turn
  (``call_0``, ``call_1``, ...). Tool results go back by tool name, which
  is looked up from the assistant turn that asked for them.
- There is no refusal signal; ``stop_reason`` is never ``"refusal"``.
"""

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx
import structlog

from copilot.infra.http import make_client, raise_for_status
from copilot.ports.errors import (
    ProviderDataInvalid,
    ProviderError,
    ProviderNotFound,
    ProviderTimeout,
    ProviderUnavailable,
)
from copilot.ports.llm import (
    AssistantTurn,
    Conversation,
    StopReason,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolResults,
    ToolSpec,
    UserMessage,
)

log = structlog.get_logger()

PROVIDER = "ollama"
ENDPOINT = "/api/chat"


def messages(conversation: Conversation) -> list[dict[str, Any]]:
    """The conversation in Ollama's chat format, system prompt first."""
    out: list[dict[str, Any]] = [{"role": "system", "content": conversation.system}]
    names: dict[str, str] = {}
    for message in conversation.messages:
        if isinstance(message, UserMessage):
            out.append({"role": "user", "content": message.text})
        elif isinstance(message, AssistantTurn):
            names = {c.id: c.name for c in message.tool_calls}
            out.append(message.provider_content or {"role": "assistant", "content": message.text})
        elif isinstance(message, ToolResults):
            for result in message.results:
                if result.call_id not in names:
                    raise ValueError(f"tool result {result.call_id!r} answers no tool call")
                content = f"ERROR: {result.content}" if result.is_error else result.content
                out.append({"role": "tool", "tool_name": names[result.call_id], "content": content})
    return out


def tools_payload(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.input_schema,
            },
        }
        for t in tools
    ]


def parse_tool_calls(raw: Any) -> tuple[ToolCall, ...]:
    """Tool calls from a message, with ids assigned in order."""
    if not isinstance(raw, list):
        raise ProviderDataInvalid(PROVIDER, "tool_calls is not a list")
    calls = []
    for i, item in enumerate(raw):
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise ProviderDataInvalid(PROVIDER, f"malformed tool call: {item!r:.200}")
        arguments = function.get("arguments", {})
        if isinstance(arguments, str):  # some models emit a JSON string
            try:
                arguments = json.loads(arguments)
            except ValueError as exc:
                raise ProviderDataInvalid(PROVIDER, "tool arguments are not JSON") from exc
        if not isinstance(arguments, dict):
            raise ProviderDataInvalid(PROVIDER, "tool arguments are not an object")
        calls.append(ToolCall(f"call_{i}", function["name"], arguments))
    return tuple(calls)


def stop_reason(done_reason: str | None, has_tool_calls: bool) -> StopReason:
    if done_reason == "length":
        return "max_tokens"
    return "tool_use" if has_tool_calls else "end_turn"


class OllamaProvider:
    """``LLMProvider`` over Ollama's chat API, streamed."""

    name = PROVIDER

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        model: str,
        max_tokens: int,
        context_tokens: int,
        temperature: float,
        think: bool | None = None,
    ) -> None:
        self._client = client
        self._model = model
        self._options = {
            "num_predict": max_tokens,
            "num_ctx": context_tokens,
            "temperature": temperature,
        }
        self._think = think

    def _body(
        self,
        conversation: Conversation,
        tools: Sequence[ToolSpec],
        output_schema: dict[str, Any] | None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        options = dict(self._options)
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages(conversation),
            "stream": True,
            "options": options,
        }
        if tools:
            body["tools"] = tools_payload(tools)
        if output_schema is not None:
            body["format"] = output_schema
        if self._think is not None:
            body["think"] = self._think
        return body

    async def stream(
        self,
        conversation: Conversation,
        tools: Sequence[ToolSpec],
        output_schema: dict[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        text: list[str] = []
        raw_calls: list[Any] = []
        final: dict[str, Any] | None = None
        try:
            async with self._client.stream(
                "POST", ENDPOINT, json=self._body(conversation, tools, output_schema, max_tokens)
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    if response.status_code == 404:  # Ollama's answer for a model not pulled
                        raise ProviderNotFound(
                            PROVIDER, f"model {self._model!r} not found: run `ollama pull`"
                        )
                    raise_for_status(PROVIDER, response)
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    chunk = _chunk(line)
                    message = chunk.get("message") or {}
                    if piece := message.get("content"):
                        text.append(piece)
                        yield TextDelta(piece)
                    if message.get("tool_calls"):
                        raw_calls += message["tool_calls"]
                    if chunk.get("done"):
                        final = chunk
                        break
        except httpx.TimeoutException as exc:
            raise _logged(ProviderTimeout(PROVIDER, type(exc).__name__)) from exc
        except httpx.TransportError as exc:
            raise _logged(
                ProviderUnavailable(PROVIDER, f"{type(exc).__name__}: is Ollama running?")
            ) from exc
        except ProviderError as exc:
            raise _logged(exc) from None
        if final is None:
            raise _logged(ProviderUnavailable(PROVIDER, "stream ended before done"))

        calls = parse_tool_calls(raw_calls)
        content = "".join(text)
        replay: dict[str, Any] = {"role": "assistant", "content": content}
        if raw_calls:
            replay["tool_calls"] = raw_calls
        turn = AssistantTurn(
            text=content,
            tool_calls=calls,
            stop_reason=stop_reason(final.get("done_reason"), bool(calls)),
            provider_content=replay,
            model=str(final.get("model", self._model)),
            input_tokens=int(final.get("prompt_eval_count", 0)),
            output_tokens=int(final.get("eval_count", 0)),
        )
        log.info(
            "llm_turn",
            provider=PROVIDER,
            model=turn.model,
            stop=turn.stop_reason,
            tools=[c.name for c in turn.tool_calls],
            input_tokens=turn.input_tokens,
            output_tokens=turn.output_tokens,
        )
        yield turn

    async def aclose(self) -> None:
        await self._client.aclose()


def _chunk(line: str) -> dict[str, Any]:
    try:
        chunk = json.loads(line)
    except ValueError as exc:
        raise ProviderDataInvalid(PROVIDER, f"invalid JSON line: {line[:200]}") from exc
    if not isinstance(chunk, dict):
        raise ProviderDataInvalid(PROVIDER, "stream chunk is not an object")
    if "error" in chunk:  # failures after the 200 arrive in the stream
        raise ProviderUnavailable(PROVIDER, str(chunk["error"])[:200])
    return chunk


def _logged(error: ProviderError) -> ProviderError:
    log.warning("llm_call_failed", provider=PROVIDER, error=str(error))
    return error


def build_ollama(
    base_url: str,
    *,
    model: str,
    max_tokens: int,
    context_tokens: int,
    temperature: float,
    timeout: float,
    think: bool | None = None,
) -> OllamaProvider:
    client = make_client(
        base_url, timeout=httpx.Timeout(connect=5.0, read=timeout, write=10.0, pool=5.0)
    )
    return OllamaProvider(
        client,
        model=model,
        max_tokens=max_tokens,
        context_tokens=context_tokens,
        temperature=temperature,
        think=think,
    )
