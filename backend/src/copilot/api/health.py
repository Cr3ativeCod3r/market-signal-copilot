"""Liveness and readiness probes.

Liveness says the process is up. Readiness runs dependency checks
(database, Redis) so an orchestrator only routes traffic to an instance
that can actually serve it.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

ReadinessCheck = Callable[[], Awaitable[None]]
"""A check raises on failure and returns ``None`` when healthy."""


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadyResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: dict[str, str]


def get_readiness_checks(request: Request) -> dict[str, ReadinessCheck]:
    checks: dict[str, ReadinessCheck] = request.app.state.readiness_checks
    return checks


router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> LiveResponse:
    """The process is running."""
    return LiveResponse()


@router.get("/ready", responses={503: {"model": ReadyResponse}})
async def ready(
    response: Response,
    checks: Annotated[dict[str, ReadinessCheck], Depends(get_readiness_checks)],
) -> ReadyResponse:
    """All registered dependencies respond. Returns 503 if any check fails."""
    results: dict[str, str] = {}
    for name, check in checks.items():
        try:
            await check()
            results[name] = "ok"
        except Exception as exc:  # a failing dependency must not crash the probe
            results[name] = f"error: {type(exc).__name__}"

    healthy = all(value == "ok" for value in results.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if healthy else "unavailable", checks=results)
