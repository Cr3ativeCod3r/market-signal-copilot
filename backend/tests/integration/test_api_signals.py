import time
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.features.build import FeatureRow
from copilot.infra.db import create_session_factory
from copilot.repositories.dashboard import refresh_dashboard
from copilot.repositories.features import FeatureWriter
from copilot.repositories.signals import SignalWriter
from tests.integration.seed import seed_instruments

K = datetime(2025, 5, 16, tzinfo=UTC)
DAY = date(2025, 5, 15)  # a Thursday
NOW = datetime(2025, 5, 16, 22, tzinfo=UTC)  # after Friday's close: one session behind
MODEL = "apitest@1"  # isolates these rows in the shared test database
N = 500


def signal_row(instrument_id: int, score: float) -> dict[str, Any]:
    long = score > 0.3
    return {
        "instrument_id": instrument_id,
        "as_of_date": DAY,
        "model_version": MODEL,
        "direction": "long" if long else "neutral",
        "score": score,
        "prob": None,
        "incomplete": False,
        "feature_version": 1,
        "input_snapshot_id": "x",
        "pipeline_version": "signals@2",
        "knowledge_cutoff": K,
        "vol_forecast": 0.25,
        "vol_source": "model",
        "var_confidence": 0.95,
        "var": 0.03,
        "cvar": 0.05,
        "stop_price": 90.0,
        "stop_distance": 0.1,
        "weight": 0.02 if long else 0.0,
        "drawdown_at_stop": 0.002 if long else 0.0,
    }


@pytest.fixture
async def seeded(engine: AsyncEngine) -> None:
    symbols = [f"PG{i:03d}" for i in range(N)]
    ids = await seed_instruments(engine, symbols)
    # Rounded scores create ties, which the symbol must break.
    scores = np.round(np.random.default_rng(0).uniform(-1, 1, N), 1)
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        await FeatureWriter(s).write(
            [FeatureRow(sym, DAY, {"rsi_14": 50.0}) for sym in symbols],
            ids,
            input_snapshot_ids=dict.fromkeys(symbols, "x"),
            knowledge_cutoff=K,
        )
        await SignalWriter(s).write(
            [signal_row(ids[sym], float(sc)) for sym, sc in zip(symbols, scores, strict=True)]
        )
        await refresh_dashboard(s)


async def _get(client: AsyncClient, **params: Any) -> Any:
    return await client.get("/v1/signals", params={"model": MODEL, **params})


async def test_cursor_walks_every_signal_once_in_order(seeded: None, api_factory) -> None:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=api_factory(NOW)), base_url="http://t") as c:
        seen: list[tuple[float, str]] = []
        cursor = None
        pages = 0
        while True:
            response = await _get(c, limit=120, **({"cursor": cursor} if cursor else {}))
            assert response.status_code == 200
            body = response.json()
            seen += [(i["score"], i["symbol"]) for i in body["items"]]
            pages += 1
            cursor = body["next_cursor"]
            if cursor is None:
                break

    assert pages == 5  # 120 + 120 + 120 + 120 + 20
    assert len(seen) == len(set(seen)) == N
    assert seen == sorted(seen, key=lambda x: (-x[0], x[1]))
    assert body["as_of_date"] == "2025-05-15"
    assert body["staleness"]["status"] == "delayed"


async def test_risk_and_filters(seeded: None, api_factory) -> None:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=api_factory(NOW)), base_url="http://t") as c:
        longs = (await _get(c, direction="long", limit=200)).json()["items"]

    assert longs
    assert all(i["direction"] == "long" for i in longs)
    assert longs[0]["risk"]["weight"] == 0.02
    assert longs[0]["risk"]["vol_source"] == "model"


async def test_bad_cursors_and_unknown_models(seeded: None, api_factory) -> None:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=api_factory(NOW)), base_url="http://t") as c:
        first = (await _get(c, limit=10)).json()
        reused = await _get(c, limit=10, cursor=first["next_cursor"], direction="long")
        garbage = await _get(c, cursor="not-a-cursor")
        unknown = await c.get("/v1/signals", params={"model": "nope@9"})

    assert reused.status_code == 422  # a cursor is only valid for the query that issued it
    assert garbage.status_code == 422
    assert unknown.status_code == 404
    assert unknown.headers["content-type"] == "application/problem+json"


async def test_first_page_meets_the_latency_budget(seeded: None, api_factory) -> None:  # type: ignore[no-untyped-def]
    """NFR: GET /v1/signals p95 < 150 ms (docs/nfr.md), in-process against a real Postgres."""
    timings = []
    async with AsyncClient(transport=ASGITransport(app=api_factory(NOW)), base_url="http://t") as c:
        await _get(c, limit=50)  # warm the connection pool
        for _ in range(50):
            start = time.perf_counter()
            response = await _get(c, limit=50)
            timings.append(time.perf_counter() - start)
            assert response.status_code == 200

    assert float(np.percentile(timings, 95)) < 0.150
