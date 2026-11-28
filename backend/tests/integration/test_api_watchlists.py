import asyncio
import uuid
from datetime import UTC, datetime

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.seed import seed_instruments

NOW = datetime(2025, 5, 16, 22, tzinfo=UTC)


def client(app) -> AsyncClient:  # type: ignore[no-untyped-def]
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t")


def new_key() -> dict[str, str]:
    return {"Idempotency-Key": f"wl-{uuid.uuid4()}"}


async def test_create_is_idempotent_and_cleans_symbols(engine: AsyncEngine, api_factory) -> None:  # type: ignore[no-untyped-def]
    await seed_instruments(engine, ["WLA", "WLB"])
    key = new_key()
    body = {"name": "Tech", "symbols": ["wla", "WLB", "WLA"]}
    async with client(api_factory(NOW)) as c:
        first = await c.post("/v1/watchlists", json=body, headers=key)
        again = await c.post("/v1/watchlists", json=body, headers=key)
        other = await c.post("/v1/watchlists", json={**body, "name": "X"}, headers=key)
        unknown = await c.post(
            "/v1/watchlists", json={"name": "Bad", "symbols": ["NOPE1"]}, headers=new_key()
        )

    assert first.status_code == 201
    assert first.json()["symbols"] == ["WLA", "WLB"]
    assert first.headers["ETag"] == '"v1"'
    assert (again.status_code, again.json()["id"]) == (200, first.json()["id"])
    assert again.headers["Idempotent-Replayed"] == "true"
    assert other.status_code == 422
    assert unknown.status_code == 422
    assert "NOPE1" in unknown.json()["detail"]


async def test_a_stale_etag_cannot_overwrite_a_newer_change(  # type: ignore[no-untyped-def]
    engine: AsyncEngine, api_factory
) -> None:
    """Two tabs load v1; both save. Only the first wins; the second gets 412, not a lost update."""
    await seed_instruments(engine, ["WLC", "WLD", "WLE"])
    async with client(api_factory(NOW)) as c:
        created = await c.post(
            "/v1/watchlists", json={"name": "Mine", "symbols": ["WLC"]}, headers=new_key()
        )
        url = created.headers["Location"]
        tag = (await c.get(url)).headers["ETag"]

        tab_a, tab_b = await asyncio.gather(
            c.put(url, json={"name": "Mine", "symbols": ["WLC", "WLD"]}, headers={"If-Match": tag}),
            c.put(url, json={"name": "Mine", "symbols": ["WLC", "WLE"]}, headers={"If-Match": tag}),
        )
        final = await c.get(url)

    assert sorted([tab_a.status_code, tab_b.status_code]) == [200, 412]
    winner = tab_a if tab_a.status_code == 200 else tab_b
    loser = tab_b if winner is tab_a else tab_a
    assert final.json()["symbols"] == winner.json()["symbols"]
    assert final.headers["ETag"] == '"v2"'
    assert loser.headers["content-type"] == "application/problem+json"


async def test_if_match_is_required_and_delete_checks_it(engine: AsyncEngine, api_factory) -> None:  # type: ignore[no-untyped-def]
    await seed_instruments(engine, ["WLF"])
    async with client(api_factory(NOW)) as c:
        created = await c.post(
            "/v1/watchlists", json={"name": "Del", "symbols": ["WLF"]}, headers=new_key()
        )
        url = created.headers["Location"]
        no_header = await c.put(url, json={"name": "Del", "symbols": []})
        garbage = await c.delete(url, headers={"If-Match": "nonsense"})
        stale = await c.delete(url, headers={"If-Match": '"v9"'})
        deleted = await c.delete(url, headers={"If-Match": created.headers["ETag"]})
        gone = await c.get(url)
        listed = await c.get("/v1/watchlists")

    assert no_header.status_code == 428
    assert garbage.status_code == 412
    assert stale.status_code == 412
    assert deleted.status_code == 204
    assert gone.status_code == 404
    assert created.json()["id"] not in [w["id"] for w in listed.json()]
