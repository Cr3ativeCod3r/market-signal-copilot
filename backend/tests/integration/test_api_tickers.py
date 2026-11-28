from datetime import UTC, date, datetime

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.seed import seed_bars, seed_instruments

KNOWN = datetime(2025, 3, 1, tzinfo=UTC)
MONDAY_NIGHT = datetime(2025, 3, 31, 22, tzinfo=UTC)


async def _get(app, path: str, **params: str):  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        return await client.get(path, params=params)


async def test_ticker_reports_staleness_in_sessions(engine: AsyncEngine, api_factory) -> None:  # type: ignore[no-untyped-def]
    ids = await seed_instruments(engine, ["APITA"])
    await seed_bars(engine, ids, date(2025, 3, 3), date(2025, 3, 28), KNOWN)  # through Friday

    response = await _get(api_factory(MONDAY_NIGHT), "/v1/tickers/apita")

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "APITA"
    assert body["data_as_of"] == "2025-03-28"
    assert body["staleness"] == {
        "status": "delayed",
        "sessions_behind": 1,
        "expected_session": "2025-03-31",
    }


async def test_bars_in_range(engine: AsyncEngine, api_factory) -> None:  # type: ignore[no-untyped-def]
    ids = await seed_instruments(engine, ["APITB"])
    await seed_bars(engine, ids, date(2025, 3, 3), date(2025, 3, 31), KNOWN)

    response = await _get(
        api_factory(MONDAY_NIGHT), "/v1/tickers/APITB/bars", start="2025-03-24", end="2025-03-28"
    )

    assert response.status_code == 200
    body = response.json()
    assert [b["date"] for b in body["bars"]] == [f"2025-03-{d}" for d in (24, 25, 26, 27, 28)]
    assert body["bars"][0]["source"] == "tiingo"
    assert body["staleness"]["status"] == "fresh"


async def test_unknown_symbol_is_a_problem_document(api_factory) -> None:  # type: ignore[no-untyped-def]
    response = await _get(api_factory(MONDAY_NIGHT), "/v1/tickers/NOPE")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == "Unknown symbol 'NOPE'."


async def test_invalid_and_oversized_ranges_are_rejected(engine: AsyncEngine, api_factory) -> None:  # type: ignore[no-untyped-def]
    await seed_instruments(engine, ["APITC"])
    app = api_factory(MONDAY_NIGHT)

    backwards = await _get(app, "/v1/tickers/APITC/bars", start="2025-03-28", end="2025-03-01")
    huge = await _get(app, "/v1/tickers/APITC/bars", start="1990-01-01", end="2025-03-28")

    assert (backwards.status_code, huge.status_code) == (422, 422)
    assert "more than" in huge.json()["detail"]
