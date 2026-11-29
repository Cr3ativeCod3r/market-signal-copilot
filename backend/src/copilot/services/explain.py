"""The explain use case: the model gathers facts with tools, then explains them.

Two phases, both streamed:

1. **Gather.** The service reads the tools itself before the model
   starts: by default all four. Measured with ``scripts/eval_grounding.py``,
   letting a small local model pick its tools cost a full model turn and
   it still asked for news in 0 of 12 cases, news questions included.
   Tools left out of ``prefetch`` are offered to the model in short,
   token-capped turns. Every call is reported as a ``ToolUsed`` event.
2. **Answer.** With tools off, the model writes the explanation as JSON
   in the ``Explanation`` schema. Its tokens stream as ``Token`` events.
   The answer is validated; a rejected one gets one repair attempt with
   the reason, then the request fails rather than show invalid output.

The final ``Completed`` event carries the explanation and its grounding
report: which numbers in it no tool returned. The service yields events
and never raises a provider error, so the HTTP layer only has to encode
them.
"""

import json
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import structlog

from copilot.domain.grounding import GroundingReport, check_grounding
from copilot.infra.metrics import EXPLAIN_OUTCOMES, EXPLAIN_TTFT
from copilot.ports.errors import ProviderError, ProviderTimeout, ProviderUnavailable
from copilot.ports.llm import (
    AssistantTurn,
    Conversation,
    LLMProvider,
    TextDelta,
    ToolCall,
    ToolResults,
    UserMessage,
)
from copilot.services.analysis_tools import ToolContext, run_tool, tool_specs
from copilot.services.explanation import Explanation, ExplanationRejected, parse_explanation

log = structlog.get_logger()

DISCLAIMER = "Educational and research use only. Not investment advice."

SYSTEM_PROMPT = """\
You explain trading signals for US stocks to a careful retail investor.
Facts come only from tools: get_signal, get_risk, get_news, get_backtest.
Rules:
- Call the tools you need for the stock in question before answering.
- Never compute, estimate or invent a number. Quote numbers exactly as a
  tool returned them, or say the data is missing.
- If signal_status is "stale", say how many sessions old the signal is.
- Backtest results are after costs and next to a benchmark; if the
  strategy trailed the benchmark, say so.
- This is not investment advice; never tell the user to buy or sell."""

ANSWER_PROMPT = """\
Now write the explanation as JSON with the keys thesis, risks,
invalidation and stance. Use only the tool results above and quote their
numbers exactly; do no arithmetic. stance is "supports", "mixed" or
"contradicts": whether the news and backtest support the signal."""

ALL_TOOLS = ("get_signal", "get_risk", "get_news", "get_backtest")
"""The default prefetch: the service reads every tool before the model starts."""


def prefetch_args(name: str, symbol: str) -> dict[str, Any]:
    return {} if name == "get_backtest" else {"symbol": symbol}


@dataclass(frozen=True, slots=True)
class Started:
    symbol: str
    model: str
    signal_model: str
    disclaimer: str = DISCLAIMER


@dataclass(frozen=True, slots=True)
class ToolUsed:
    name: str
    input: dict[str, Any]
    ok: bool
    error: str | None = None
    by_service: bool = False
    """True when the service called it itself (prefetch), not the model."""


@dataclass(frozen=True, slots=True)
class Token:
    text: str


@dataclass(frozen=True, slots=True)
class Retrying:
    """The answer was rejected; tokens restart from scratch."""

    reason: str


@dataclass(frozen=True, slots=True)
class Completed:
    explanation: Explanation
    grounding: GroundingReport
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class Failed:
    code: str
    detail: str
    retryable: bool


ExplainEvent = Started | ToolUsed | Token | Retrying | Completed | Failed


@dataclass(slots=True)
class _Run:
    conversation: Conversation
    outputs: list[Any] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0

    def count(self, turn: AssistantTurn) -> None:
        self.input_tokens += turn.input_tokens
        self.output_tokens += turn.output_tokens


def user_prompt(symbol: str, question: str | None, facts: dict[str, Any]) -> str:
    ask = question.strip() if question else "Why is the signal what it is, and what are the risks?"
    return (
        f"Stock: {symbol}\nQuestion: {ask}\n\n"
        f"Tool results already gathered:\n{json.dumps(facts, indent=1)}"
    )


def answer_text(explanation: Explanation) -> str:
    """All the prose the user will read, for the grounding check."""
    return "\n".join([explanation.thesis, *explanation.risks, *explanation.invalidation])


class Explainer:
    def __init__(
        self,
        llm: LLMProvider,
        *,
        max_tool_rounds: int,
        gather_max_tokens: int,
        prefetch: Sequence[str] = ALL_TOOLS,
    ) -> None:
        self._llm = llm
        self._max_tool_rounds = max_tool_rounds
        self._gather_max_tokens = gather_max_tokens
        self._prefetch_tools = tuple(prefetch)

    async def explain(
        self, ctx: ToolContext, symbol: str, question: str | None = None
    ) -> AsyncIterator[ExplainEvent]:
        started = time.perf_counter()
        yield Started(symbol, self._llm.name, ctx.signal_model)
        run = _Run(Conversation(SYSTEM_PROMPT))
        try:
            facts: dict[str, Any] = {}
            async for event in self._prefetch(ctx, symbol, run, facts):
                yield event
            run.conversation = run.conversation.add(
                UserMessage(user_prompt(symbol, question, facts))
            )
            async for event in self._gather(ctx, run):
                yield event
            async for event in self._answer(run, started):
                yield event
        except ProviderError as exc:
            EXPLAIN_OUTCOMES.labels("failed").inc()
            log.warning("explain_failed", symbol=symbol, error=str(exc))
            code = "llm_timeout" if isinstance(exc, ProviderTimeout) else "llm_unavailable"
            yield Failed(code, f"The language model failed: {exc.detail}", exc.transient)

    async def _turn(self, conversation: Conversation, **kwargs: Any) -> AssistantTurn:
        async for event in self._llm.stream(conversation, **kwargs):
            if isinstance(event, AssistantTurn):
                return event
        raise ProviderUnavailable(self._llm.name, "stream ended without a turn")

    async def _prefetch(
        self, ctx: ToolContext, symbol: str, run: _Run, facts: dict[str, Any]
    ) -> AsyncIterator[ExplainEvent]:
        """The facts every explanation needs, read before the model starts.

        Letting the model ask for them costs a full model turn (often
        hundreds of tokens of preamble) to learn what we already know it
        needs. Reading them here takes milliseconds.
        """
        for name in self._prefetch_tools:
            args = prefetch_args(name, symbol)
            outcome = await run_tool(ctx, ToolCall(f"prefetch_{name}", name, args))
            error = outcome.result.content if outcome.result.is_error else None
            yield ToolUsed(name, args, error is None, error, by_service=True)
            if outcome.data is not None:
                data = outcome.data.model_dump(mode="json")
                run.outputs.append(data)
                facts[name] = data
            else:
                facts[name] = {"error": error}

    async def _gather(self, ctx: ToolContext, run: _Run) -> AsyncIterator[ExplainEvent]:
        """Short turns in which the model may ask for news or a backtest.

        Output is capped at ``gather_max_tokens``: these turns only pick
        tools. Whatever prose the model writes here is discarded, so
        there is no point letting it write much.
        """
        tools = [t for t in tool_specs() if t.name not in self._prefetch_tools]
        if not tools:
            return
        names = " or ".join(t.name for t in tools)
        run.conversation = run.conversation.add(
            UserMessage(
                f"If the question needs more data, call {names} now. Otherwise reply: ready."
            )
        )
        for _ in range(self._max_tool_rounds):
            turn = await self._turn(
                run.conversation, tools=tools, max_tokens=self._gather_max_tokens
            )
            run.count(turn)
            if not turn.tool_calls:
                return
            results = []
            for call in turn.tool_calls:
                outcome = await run_tool(ctx, call)
                results.append(outcome.result)
                if outcome.data is not None:
                    run.outputs.append(outcome.data.model_dump(mode="json"))
                error = outcome.result.content if outcome.result.is_error else None
                yield ToolUsed(call.name, call.input, error is None, error)
            run.conversation = run.conversation.add(turn, ToolResults(tuple(results)))

    async def _answer(self, run: _Run, started: float) -> AsyncIterator[ExplainEvent]:
        conversation = run.conversation.add(UserMessage(ANSWER_PROMPT))
        schema = Explanation.json_schema()
        first_token = True
        for attempt in range(2):
            turn: AssistantTurn | None = None
            async for event in self._llm.stream(conversation, tools=[], output_schema=schema):
                if isinstance(event, TextDelta):
                    if first_token:
                        EXPLAIN_TTFT.observe(time.perf_counter() - started)
                        first_token = False
                    yield Token(event.text)
                else:
                    turn = event
            if turn is None:
                raise ProviderUnavailable(self._llm.name, "stream ended without a turn")
            run.count(turn)
            try:
                explanation = parse_explanation(turn.text)
            except ExplanationRejected as exc:
                log.info("explanation_rejected", attempt=attempt, reason=exc.reason)
                if attempt == 1:
                    EXPLAIN_OUTCOMES.labels("rejected").inc()
                    yield Failed("invalid_output", f"The answer was malformed: {exc.reason}", True)
                    return
                yield Retrying(exc.reason)
                conversation = conversation.add(
                    turn,
                    UserMessage(
                        f"That answer was rejected: {exc.reason}. "
                        "Reply again with only the JSON object."
                    ),
                )
                continue
            grounding = check_grounding(answer_text(explanation), run.outputs)
            EXPLAIN_OUTCOMES.labels("grounded" if grounding.grounded else "ungrounded").inc()
            log.info(
                "explain_completed",
                grounded=grounding.grounded,
                ungrounded=list(grounding.ungrounded),
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
                seconds=round(time.perf_counter() - started, 2),
            )
            yield Completed(explanation, grounding, run.input_tokens, run.output_tokens)
            return
