"""Scripted ``LLMProvider`` for tests and offline evaluation.

No LLM is called in CI (CLAUDE.md section 7). The fake replays a fixed
list of turns in order, streams each turn's text in small pieces like a
real provider would, and records what it was asked, so tests can check
the conversation the service built.
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

from copilot.ports.errors import ProviderError
from copilot.ports.llm import AssistantTurn, Conversation, StreamEvent, TextDelta, ToolSpec


@dataclass(frozen=True, slots=True)
class Call:
    conversation: Conversation
    tools: tuple[ToolSpec, ...]
    output_schema: dict[str, Any] | None
    max_tokens: int | None = None


class FakeLLM:
    """Replays ``script``: an ``AssistantTurn`` to return, or a ``ProviderError`` to raise."""

    name = "fake"

    def __init__(
        self, script: Sequence[AssistantTurn | ProviderError], chunk_size: int = 8
    ) -> None:
        self._script = list(script)
        self._chunk_size = chunk_size
        self.calls: list[Call] = []

    async def stream(
        self,
        conversation: Conversation,
        tools: Sequence[ToolSpec],
        output_schema: dict[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        self.calls.append(Call(conversation, tuple(tools), output_schema, max_tokens))
        if not self._script:
            raise AssertionError(
                "FakeLLM script exhausted: the service asked for one turn too many"
            )
        step = self._script.pop(0)
        if isinstance(step, ProviderError):
            raise step
        for i in range(0, len(step.text), self._chunk_size):
            yield TextDelta(step.text[i : i + self._chunk_size])
        yield step
