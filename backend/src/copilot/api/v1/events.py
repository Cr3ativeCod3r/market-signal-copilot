"""GET /v1/events: change notifications over SSE, from the transactional outbox.

Each event has the outbox id as its SSE ``id``. Browsers send it back
as ``Last-Event-ID`` when they reconnect, so a dropped connection or an
API restart loses nothing (at-least-once). An idle stream sends a
comment line now and then to keep proxies from closing it, and ends
after ``events_max_stream_seconds``; the client simply reconnects.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from copilot.api.deps import SettingsDep
from copilot.services.events import tail_events

router = APIRouter(prefix="/v1/events", tags=["events"])


@router.get(
    "",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-sent events"}},
)
async def events(
    request: Request,
    settings: SettingsDep,
    last_event_id: Annotated[
        int | None,
        Header(ge=0, description="Id of the last event received; resume after it."),
    ] = None,
) -> StreamingResponse:
    """Stream events such as ``signals_updated``. Handlers must tolerate duplicates."""

    async def stream() -> AsyncIterator[str]:
        yield f"retry: {int(settings.events_poll_seconds * 1000)}\n\n"
        async for event in tail_events(
            request.app.state.sessions,
            last_event_id,
            poll_seconds=settings.events_poll_seconds,
            max_seconds=settings.events_max_stream_seconds,
            sleep=asyncio.sleep,
        ):
            if event is None:
                yield ": idle\n\n"
                continue
            data = json.dumps(
                {**event.payload, "created_at": event.created_at.isoformat()},
                separators=(",", ":"),
            )
            yield f"id: {event.id}\nevent: {event.event_type}\ndata: {data}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
