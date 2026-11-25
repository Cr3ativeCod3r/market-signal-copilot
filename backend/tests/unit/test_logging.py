import json

import pytest
import structlog
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from copilot.infra.logging import REQUEST_ID_HEADER, RequestIdMiddleware, configure_logging


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/ping")
    async def ping() -> dict[str, str]:
        structlog.get_logger().info("ping_handled")
        return {"ok": "yes"}

    return app


async def _get(app: FastAPI, headers: dict[str, str] | None = None) -> tuple[str, str]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        response = await client.get("/ping", headers=headers)
    return response.headers[REQUEST_ID_HEADER], response.text


async def test_generates_request_id_and_logs_it(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")

    request_id, _ = await _get(_app())

    event = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert event["event"] == "ping_handled"
    assert event["request_id"] == request_id
    assert len(request_id) == 32


async def test_reuses_incoming_request_id(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")

    request_id, _ = await _get(_app(), headers={REQUEST_ID_HEADER: "abc-123"})

    assert request_id == "abc-123"
    assert '"request_id": "abc-123"' in capsys.readouterr().out
