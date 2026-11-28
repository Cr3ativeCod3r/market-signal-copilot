import asyncio
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.backtest.run import BacktestConfig
from copilot.infra.db import create_session_factory
from copilot.infra.tables import backtest_requests
from copilot.repositories.backtest_requests import BacktestRequestRepository
from copilot.services import backtest_requests as service
from copilot.services.backtest_requests import run_next, submit
from tests.synthetic import synthetic_snapshot

NOW = datetime(2025, 5, 16, 22, tzinfo=UTC)
SMALL = BacktestConfig(min_train_sessions=300, test_size=100, top_n=5)


@pytest.fixture
async def empty_queue(engine: AsyncEngine) -> None:
    """The queue is shared by every test in this database; worker tests need it to themselves."""
    async with engine.begin() as conn:
        await conn.execute(backtest_requests.delete())


def key() -> str:
    return f"test-{uuid.uuid4()}"


async def count(engine: AsyncEngine, idempotency_key: str) -> int:
    async with engine.connect() as conn:
        return int(
            (
                await conn.execute(
                    select(func.count()).where(
                        backtest_requests.c.idempotency_key == idempotency_key
                    )
                )
            ).scalar_one()
        )


async def test_concurrent_posts_with_one_key_make_one_request(
    engine: AsyncEngine,
    tmp_path: Path,
    api_factory,  # type: ignore[no-untyped-def]
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    app = api_factory(NOW, snapshot_dir=str(tmp_path))
    k = key()
    body = {"snapshot_id": snapshot.snapshot_id, "strategy": "baseline"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        responses = await asyncio.gather(
            *(c.post("/v1/backtests", json=body, headers={"Idempotency-Key": k}) for _ in range(10))
        )

    assert {r.status_code for r in responses} == {202}
    assert len({r.json()["id"] for r in responses}) == 1
    assert sum("Idempotent-Replayed" not in r.headers for r in responses) == 1
    assert responses[0].headers["Location"] == f"/v1/backtests/{responses[0].json()['id']}"
    assert await count(engine, k) == 1


async def test_reused_key_missing_key_and_unknown_snapshot(
    tmp_path: Path,
    api_factory,  # type: ignore[no-untyped-def]
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    app = api_factory(NOW, snapshot_dir=str(tmp_path))
    k = key()
    body = {"snapshot_id": snapshot.snapshot_id, "strategy": "baseline"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        await c.post("/v1/backtests", json=body, headers={"Idempotency-Key": k})
        other = await c.post(
            "/v1/backtests", json={**body, "seed": 7}, headers={"Idempotency-Key": k}
        )
        missing = await c.post("/v1/backtests", json=body)
        unknown = await c.post(
            "/v1/backtests",
            json={**body, "snapshot_id": "0" * 16},
            headers={"Idempotency-Key": key()},
        )

    assert other.status_code == 422
    assert "different request" in other.json()["detail"]
    assert missing.status_code == 422
    assert unknown.status_code == 422
    assert unknown.headers["content-type"] == "application/problem+json"


async def test_worker_runs_a_request_once(
    engine: AsyncEngine, tmp_path: Path, empty_queue: None
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    sessions = create_session_factory(engine)
    async with sessions() as s:
        submitted = await submit(
            s, tmp_path, idempotency_key=key(), snapshot_id=snapshot.snapshot_id,
            config=SMALL, seed=11,
        )  # fmt: skip
    assert submitted.request.status == "queued"

    done = await run_next(sessions, tmp_path, stale_after_seconds=3600, max_attempts=3)
    idle = await run_next(sessions, tmp_path, stale_after_seconds=3600, max_attempts=3)

    assert done is not None
    assert (done.id, done.status, done.attempts) == (submitted.request.id, "succeeded", 1)
    assert done.backtest_run_id is not None
    assert idle is None

    async with sessions() as s:  # same inputs, new key: answered from the stored run
        again = await submit(
            s, tmp_path, idempotency_key=key(), snapshot_id=snapshot.snapshot_id,
            config=SMALL, seed=11,
        )  # fmt: skip
    assert (again.request.status, again.request.backtest_run_id) == (
        "succeeded",
        done.backtest_run_id,
    )


async def test_a_request_whose_worker_died_is_reclaimed(
    engine: AsyncEngine, tmp_path: Path, empty_queue: None
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    sessions = create_session_factory(engine)
    async with sessions() as s:
        submitted = await submit(
            s, tmp_path, idempotency_key=key(), snapshot_id=snapshot.snapshot_id,
            config=SMALL, seed=12,
        )  # fmt: skip
    async with sessions() as s, s.begin():  # a worker claims it, then crashes
        crashed = await BacktestRequestRepository(s).claim_next(3600, 3)
    assert crashed is not None
    assert crashed.id == submitted.request.id

    fresh = await run_next(sessions, tmp_path, stale_after_seconds=3600, max_attempts=3)
    assert fresh is None  # still within its lease: nobody steals it

    reclaimed = await run_next(sessions, tmp_path, stale_after_seconds=0, max_attempts=3)
    assert reclaimed is not None
    assert (reclaimed.id, reclaimed.status, reclaimed.attempts) == (crashed.id, "succeeded", 2)


async def test_a_failing_run_is_recorded(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, empty_queue: None
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    sessions = create_session_factory(engine)
    async with sessions() as s:
        submitted = await submit(
            s, tmp_path, idempotency_key=key(), snapshot_id=snapshot.snapshot_id,
            config=SMALL, seed=13,
        )  # fmt: skip

    async def boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise RuntimeError("disk full")

    monkeypatch.setattr(service, "run_or_get", boom)
    with pytest.raises(RuntimeError):
        await run_next(sessions, tmp_path, stale_after_seconds=3600, max_attempts=3)

    async with sessions() as s:
        failed = await BacktestRequestRepository(s).get(submitted.request.id)
    assert failed is not None
    assert failed.status == "failed"
    assert failed.error is not None
    assert "disk full" in failed.error


async def test_read_and_compare_backtests(
    engine: AsyncEngine,
    tmp_path: Path,
    api_factory,
    empty_queue: None,  # type: ignore[no-untyped-def]
) -> None:
    snapshot = synthetic_snapshot(tmp_path)
    sessions = create_session_factory(engine)
    ids = []
    for strategy in ("baseline", "lgbm"):
        config = BacktestConfig(strategy=strategy, min_train_sessions=300, test_size=100, top_n=5)
        async with sessions() as s:
            submitted = await submit(
                s, tmp_path, idempotency_key=key(), snapshot_id=snapshot.snapshot_id,
                config=config, seed=21,
            )  # fmt: skip
        ids.append(submitted.request.id)
    async with sessions() as s:
        queued = await submit(
            s, tmp_path, idempotency_key=key(), snapshot_id=snapshot.snapshot_id,
            config=SMALL, seed=22,
        )  # fmt: skip
    await run_next(sessions, tmp_path, stale_after_seconds=3600, max_attempts=3)
    await run_next(sessions, tmp_path, stale_after_seconds=3600, max_attempts=3)

    app = api_factory(NOW, snapshot_dir=str(tmp_path))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        detail = await c.get(f"/v1/backtests/{ids[0]}")
        pending = await c.get(f"/v1/backtests/{queued.request.id}")
        compared = await c.get("/v1/backtests/compare", params={"a": ids[0], "b": ids[1]})
        unfinished = await c.get(
            "/v1/backtests/compare", params={"a": ids[0], "b": queued.request.id}
        )
        missing = await c.get("/v1/backtests/999999999")

    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "succeeded"
    assert body["result"]["metrics"]["benchmark"]["cagr"] is not None
    assert pending.json()["result"] is None  # 3rd in line: the worker ran only two
    assert compared.status_code == 200
    comparison = compared.json()
    assert comparison["same_snapshot"] is True
    expected = (
        comparison["b"]["result"]["metrics"]["strategy"]["cagr"]
        - comparison["a"]["result"]["metrics"]["strategy"]["cagr"]
    )
    assert abs(comparison["difference"]["cagr"] - expected) < 1e-6
    assert unfinished.status_code == 422
    assert missing.status_code == 404
    assert missing.headers["content-type"] == "application/problem+json"
