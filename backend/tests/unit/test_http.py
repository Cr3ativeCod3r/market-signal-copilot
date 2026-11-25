import httpx
import pytest
import respx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import (
    ProviderAuthError,
    ProviderDataInvalid,
    ProviderError,
    ProviderNotFound,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)

BASE = "https://api.example.test"


def test_client_has_explicit_timeouts() -> None:
    client = make_client(BASE)
    assert client.timeout.connect == 5.0
    assert client.timeout.read == 20.0


@pytest.mark.parametrize(
    ("route", "expected"),
    [
        (httpx.Response(429, headers={"Retry-After": "30"}), ProviderRateLimited),
        (httpx.Response(401), ProviderAuthError),
        (httpx.Response(404), ProviderNotFound),
        (httpx.Response(503), ProviderUnavailable),
        (httpx.Response(400, text="bad"), ProviderDataInvalid),
        (httpx.Response(200, text="not json{"), ProviderDataInvalid),
        (httpx.ReadTimeout("slow"), ProviderTimeout),
        (httpx.ConnectError("refused"), ProviderUnavailable),
    ],
)
@respx.mock
async def test_failures_map_to_typed_errors(
    route: httpx.Response | Exception, expected: type[ProviderError]
) -> None:
    respx.get(f"{BASE}/x").mock(side_effect=[route])

    async with make_client(BASE) as client:
        with pytest.raises(expected) as info:
            await get_json(client, "test", "/x")

    if isinstance(info.value, ProviderRateLimited):
        assert info.value.retry_after == 30.0


@respx.mock
async def test_success_returns_parsed_json() -> None:
    respx.get(f"{BASE}/x", params={"a": "1"}).mock(return_value=httpx.Response(200, json=[1, 2]))

    async with make_client(BASE) as client:
        assert await get_json(client, "test", "/x", {"a": "1"}) == [1, 2]
