"""LLM port: the only way the application talks to a language model.

The model never computes a number in this project. It reads the output
of deterministic tools and explains it (CLAUDE.md rule 9). So the port
is shaped around a tool-calling conversation, in our own types: the
services and the grounding check never see an SDK object, and tests run
the whole explain flow against a scripted fake.

An assistant turn keeps the provider's own content (``provider_content``)
next to the parsed text and tool calls, so the adapter that produced it
can send the turn back in the provider's exact wire format. Only that
adapter reads it.
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

StopReason = Literal["end_turn", "tool_use", "max_tokens", "refusal"]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool the model may call. ``input_schema`` is JSON Schema, closed (no extra keys)."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolResult:
    call_id: str
    content: str
    """JSON text of the tool's output, or an error message."""
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class UserMessage:
    text: str


@dataclass(frozen=True, slots=True)
class AssistantTurn:
    """One model response: its text, the tools it wants called, and why it stopped."""

    text: str
    tool_calls: tuple[ToolCall, ...]
    stop_reason: StopReason
    provider_content: Any = None
    """Opaque: replayed by the adapter that produced it, never read elsewhere."""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class ToolResults:
    results: tuple[ToolResult, ...]


Message = UserMessage | AssistantTurn | ToolResults


@dataclass(frozen=True, slots=True)
class Conversation:
    system: str
    messages: tuple[Message, ...] = field(default_factory=tuple)

    def add(self, *messages: Message) -> "Conversation":
        return Conversation(self.system, (*self.messages, *messages))


@dataclass(frozen=True, slots=True)
class TextDelta:
    """A piece of the answer, streamed as it is generated."""

    text: str


StreamEvent = TextDelta | AssistantTurn
"""A stream yields text deltas and ends with exactly one complete AssistantTurn."""


class LLMProvider(Protocol):
    name: str

    def stream(
        self,
        conversation: Conversation,
        tools: Sequence[ToolSpec],
        output_schema: dict[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """One model turn, streamed.

        ``output_schema``, when given, constrains the final answer to JSON
        matching it. ``max_tokens`` caps this turn's output below the
        provider's default, for turns that only need to pick tools.
        Raises ``ProviderError`` subtypes (``ports.errors``), never SDK
        exceptions.
        """
        ...
