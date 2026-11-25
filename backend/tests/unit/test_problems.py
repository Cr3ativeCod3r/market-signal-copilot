import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from copilot.api.app import create_app
from copilot.domain.errors import (
    ConflictError,
    DomainError,
    InvalidRequestError,
    NotFoundError,
    OverloadedError,
    PreconditionFailedError,
)
from copilot.infra.settings import Settings


def _app(exc: Exception) -> FastAPI:
    app = create_app(Settings(env="test", _env_file=None))  # type: ignore[call-arg]

    @app.get("/boom")
    async def boom() -> None:
        raise exc

    @app.get("/typed/{n}")
    async def typed(n: int) -> int:
        return n

    return app


async def _get(app: FastAPI, path: str = "/boom"):  # type: ignore[no-untyped-def]
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        return await client.get(path)


@pytest.mark.parametrize(
    ("exc", "status"),
    [
        (NotFoundError("no such ticker"), 404),
        (ConflictError("key reused"), 409),
        (InvalidRequestError("bad range"), 422),
        (PreconditionFailedError("stale etag"), 412),
        (DomainError("generic"), 400),
    ],
)
async def test_domain_errors_map_to_problem_details(exc: DomainError, status: int) -> None:
    response = await _get(_app(exc))

    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == status
    assert body["detail"] == exc.detail
    assert body["instance"] == "/boom"


async def test_overloaded_sets_retry_after() -> None:
    response = await _get(_app(OverloadedError("busy", retry_after_seconds=7)))

    assert response.status_code == 503
    assert response.headers["retry-after"] == "7"


async def test_request_validation_is_problem_details() -> None:
    response = await _get(_app(RuntimeError()), "/typed/not-a-number")

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["path", "n"]


async def test_unhandled_error_does_not_leak_internals() -> None:
    response = await _get(_app(RuntimeError("db password is hunter2")))

    assert response.status_code == 500
    assert "hunter2" not in response.text
