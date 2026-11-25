"""HTTP plumbing shared by provider adapters.

Every client has an explicit timeout (never the library default), and
every failure is translated into a typed ``ProviderError`` in one place.
"""

from typing import Any

import httpx

from copilot.ports.errors import (
    ProviderAuthError,
    ProviderDataInvalid,
    ProviderNotFound,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)

DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)


def make_client(
    base_url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
) -> httpx.AsyncClient:
    """Build an ``AsyncClient`` with explicit timeouts."""
    return httpx.AsyncClient(base_url=base_url, headers=headers, timeout=timeout)


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None  # HTTP-date form: let the retry policy pick a backoff


def raise_for_status(provider: str, response: httpx.Response) -> None:
    """Map an HTTP status to a typed provider error. Returns on 2xx."""
    code = response.status_code
    if code < 400:
        return
    if code == 429:
        raise ProviderRateLimited(provider, "HTTP 429", retry_after=_retry_after(response))
    if code in (401, 403):
        raise ProviderAuthError(provider, f"HTTP {code}: check the API key")
    if code == 404:
        raise ProviderNotFound(provider, "HTTP 404")
    if code >= 500:
        raise ProviderUnavailable(provider, f"HTTP {code}")
    raise ProviderDataInvalid(provider, f"HTTP {code}: {response.text[:200]}")


async def get(
    client: httpx.AsyncClient, provider: str, path: str, params: dict[str, Any] | None = None
) -> httpx.Response:
    """GET with network failures mapped to typed errors."""
    try:
        response = await client.get(path, params=params)
    except httpx.TimeoutException as exc:
        raise ProviderTimeout(provider, f"{type(exc).__name__} on {path}") from exc
    except httpx.TransportError as exc:
        raise ProviderUnavailable(provider, f"{type(exc).__name__} on {path}") from exc
    raise_for_status(provider, response)
    return response


async def get_json(
    client: httpx.AsyncClient, provider: str, path: str, params: dict[str, Any] | None = None
) -> Any:
    response = await get(client, provider, path, params)
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderDataInvalid(provider, f"invalid JSON from {path}") from exc
