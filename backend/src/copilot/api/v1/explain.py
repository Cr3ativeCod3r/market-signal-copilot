"""POST /v1/explain: an LLM explanation of one stock's signal, streamed over SSE.

The only endpoint that calls an external system on the request path
(CLAUDE.md rule 4), so it streams: the first tool event arrives at once
and answer tokens as they are generated. The response is
``text/event-stream`` with these events, each ``data`` a JSON object:

- ``started``: symbol, model, disclaimer;
- ``tool``: a tool the model (or the service) called, and whether it worked;
- ``token``: a piece of the answer (raw JSON text while it is written);
- ``retry``: the answer was rejected; discard the tokens so far;
- ``explanation``: the validated explanation and its grounding report;
- ``error``: the request failed; ``retryable`` says whether to try again.

Errors before the stream starts (unknown symbol, bad body) are ordinary
Problem Details responses. Once the stream has started the status is
already 200, so failures arrive as an ``error`` event.
"""

import dataclasses
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from starlette.background import BackgroundTask

from copilot.api.deps import CalendarDep, ClockDep, SessionDep, SettingsDep
from copilot.domain.errors import NotFoundError, OverloadedError
from copilot.infra.concurrency import ConcurrencyLimiter
from copilot.infra.metrics import EXPLAIN_OUTCOMES
from copilot.repositories.instruments import InstrumentRepository
from copilot.services.analysis_tools import ToolContext
from copilot.services.explain import (
    Completed,
    Explainer,
    ExplainEvent,
    Failed,
    Retrying,
    Started,
    Token,
    ToolUsed,
)

router = APIRouter(prefix="/v1/explain", tags=["explain"])

_EVENT_NAMES: dict[type, str] = {
    Started: "started",
    ToolUsed: "tool",
    Token: "token",
    Retrying: "retry",
    Completed: "explanation",
    Failed: "error",
}


class ExplainRequest(BaseModel):
    symbol: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z][A-Za-z.\-]{0,9}$"
        ),
    ]
    question: str | None = Field(default=None, max_length=500)


def event_data(event: ExplainEvent) -> dict[str, Any]:
    if isinstance(event, Completed):
        return {
            "explanation": event.explanation.model_dump(),
            "grounding": {
                "grounded": event.grounding.grounded,
                "checked": event.grounding.checked,
                "ungrounded": list(event.grounding.ungrounded),
            },
            "input_tokens": event.input_tokens,
            "output_tokens": event.output_tokens,
        }
    return dataclasses.asdict(event)


def sse(event_id: int, event: ExplainEvent) -> str:
    data = json.dumps(event_data(event), separators=(",", ":"))
    return f"id: {event_id}\nevent: {_EVENT_NAMES[type(event)]}\ndata: {data}\n\n"


@router.post(
    "",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"text/event-stream": {}}, "description": "Server-sent events"},
        404: {"description": "Unknown symbol"},
        503: {"description": "Too many explanations in progress; see Retry-After"},
    },
)
async def explain(
    body: ExplainRequest,
    request: Request,
    session: SessionDep,
    clock: ClockDep,
    calendar: CalendarDep,
    settings: SettingsDep,
) -> StreamingResponse:
    """Stream an explanation of the symbol's latest signal. Not investment advice."""
    if await InstrumentRepository(session).get(body.symbol) is None:
        raise NotFoundError(f"Unknown symbol {body.symbol!r}.")
    limiter: ConcurrencyLimiter = request.app.state.explain_slots
    slot = limiter.try_acquire()
    if slot is None:
        EXPLAIN_OUTCOMES.labels("shed").inc()
        raise OverloadedError(
            "The explanation model is busy. Try again shortly.",
            retry_after_seconds=settings.explain_retry_after_seconds,
        )
    explainer = Explainer(
        request.app.state.llm,
        max_tool_rounds=settings.explain_max_tool_rounds,
        gather_max_tokens=settings.explain_gather_max_tokens,
        prefetch=settings.explain_prefetch_tools,
    )
    sessions = request.app.state.sessions

    async def stream() -> AsyncIterator[str]:
        # Its own session: the request's may be closed once the response starts.
        try:
            async with sessions() as tool_session:
                ctx = ToolContext(
                    session=tool_session,
                    clock=clock,
                    calendar=calendar,
                    signal_model=settings.explain_signal_model,
                    sentiment_model=settings.sentiment_model_version,
                    news_days=settings.explain_news_days,
                    max_headlines=settings.explain_max_headlines,
                )
                event_id = 0
                async for event in explainer.explain(ctx, body.symbol, body.question):
                    event_id += 1
                    yield sse(event_id, event)
        finally:
            slot.release()

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        # Also after the response, in case the client left before the stream began.
        background=BackgroundTask(slot.release),
    )
