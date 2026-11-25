from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from copilot.api.app import create_app
from copilot.infra.settings import Settings


def _app(checks: dict | None = None) -> FastAPI:  # type: ignore[type-arg]
    return create_app(Settings(env="test", _env_file=None), checks)  # type: ignore[call-arg]


async def _get(app: FastAPI, path: str) -> tuple[int, dict]:  # type: ignore[type-arg]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        response = await client.get(path)
    return response.status_code, response.json()


async def test_live_is_always_ok() -> None:
    assert await _get(_app(), "/health/live") == (200, {"status": "ok"})


async def test_ready_ok_when_all_checks_pass() -> None:
    async def ok() -> None:
        return None

    code, body = await _get(_app({"db": ok}), "/health/ready")

    assert code == 200
    assert body == {"status": "ok", "checks": {"db": "ok"}}


async def test_ready_503_when_a_check_fails() -> None:
    async def ok() -> None:
        return None

    async def broken() -> None:
        raise ConnectionError("redis down")

    code, body = await _get(_app({"db": ok, "redis": broken}), "/health/ready")

    assert code == 503
    assert body["status"] == "unavailable"
    assert body["checks"] == {"db": "ok", "redis": "error: ConnectionError"}
