"""Submit backtests idempotently; the worker runs them from the same table.

The API never runs a backtest itself (a run on the full snapshot takes
minutes). It records the request and answers 202; the worker claims it.
Because the request row is the queue entry, there is no moment where a
request exists but was never queued, or was queued but not recorded.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.backtest.run import CODE_VERSION, BacktestConfig, cache_key
from copilot.domain.errors import InvalidRequestError, NotFoundError
from copilot.repositories.backtest_requests import BacktestRequestRepository, StoredRequest
from copilot.repositories.backtests import BacktestRepository, StoredRun
from copilot.services.backtests import run_or_get
from copilot.snapshots.store import snapshot_exists

log = structlog.get_logger()

MAX_ERROR_CHARS = 2_000


@dataclass(frozen=True, slots=True)
class Submission:
    request: StoredRequest
    created: bool
    """False when the key had been used already: a replay, not a new request."""


def request_hash(snapshot_id: str, config: BacktestConfig, seed: int) -> str:
    body = json.dumps(
        {"snapshot": snapshot_id, "config": config.canonical(), "seed": seed}, sort_keys=True
    )
    return hashlib.sha256(body.encode()).hexdigest()


async def submit(
    session: AsyncSession,
    snapshot_root: Path,
    *,
    idempotency_key: str,
    snapshot_id: str,
    config: BacktestConfig,
    seed: int,
) -> Submission:
    """Record a backtest request once per idempotency key.

    A result already stored for the same inputs (same cache key) makes the
    request succeed at once, without queueing.

    Raises:
        InvalidRequestError: unknown snapshot, or the key was used for a
            different request.
    """
    digest = request_hash(snapshot_id, config, seed)
    repo = BacktestRequestRepository(session)
    existing = await repo.by_key(idempotency_key)
    if existing is None:
        if not snapshot_exists(snapshot_root, snapshot_id):
            raise InvalidRequestError(f"Unknown snapshot {snapshot_id!r}.")
        cached = await BacktestRepository(session).by_key(
            cache_key(snapshot_id, config, CODE_VERSION, seed)
        )
        stored, created = await repo.create(
            idempotency_key=idempotency_key,
            request_hash=digest,
            snapshot_id=snapshot_id,
            config=config.canonical(),
            seed=seed,
            status="succeeded" if cached else "queued",
            backtest_run_id=cached.id if cached else None,
        )
        await session.commit()
    else:
        stored, created = existing, False
    if stored.request_hash != digest:
        raise InvalidRequestError(
            "Idempotency-Key was already used for a different request. Use a new key."
        )
    return Submission(stored, created)


async def run_next(
    sessions: async_sessionmaker[AsyncSession],
    snapshot_root: Path,
    *,
    stale_after_seconds: int,
    max_attempts: int,
) -> StoredRequest | None:
    """Claim one request and run it. Returns the request as finished, or None if idle.

    A worker that dies mid-run leaves the request ``running``; after
    ``stale_after_seconds`` another worker reclaims it. Running a request
    twice is harmless: the run is deterministic and stored once per cache key.
    """
    async with sessions() as s, s.begin():
        claimed = await BacktestRequestRepository(s).claim_next(stale_after_seconds, max_attempts)
    if claimed is None:
        return None
    bound = log.bind(request_id=claimed.id, attempt=claimed.attempts)
    try:
        outcome = await run_or_get(
            sessions,
            snapshot_root,
            claimed.snapshot_id,
            BacktestConfig.from_canonical(claimed.config),
            claimed.seed,
        )
    except Exception as exc:  # any failure is recorded on the request, then re-raised
        async with sessions() as s, s.begin():
            await BacktestRequestRepository(s).finish(claimed.id, error=repr(exc)[:MAX_ERROR_CHARS])
        bound.warning("backtest_request_failed", error=repr(exc))
        raise
    async with sessions() as s, s.begin():
        repo = BacktestRequestRepository(s)
        await repo.finish(claimed.id, run_id=outcome.run.id)
        finished = await repo.get(claimed.id)
    bound.info("backtest_request_succeeded", run_id=outcome.run.id, cached=outcome.cached)
    return finished


@dataclass(frozen=True, slots=True)
class RequestView:
    request: StoredRequest
    run: StoredRun | None
    """The stored result, once the request succeeded."""


async def get_request(session: AsyncSession, request_id: int) -> RequestView:
    """A request and, when it succeeded, its run.

    Raises:
        NotFoundError: no such request.
    """
    request = await BacktestRequestRepository(session).get(request_id)
    if request is None:
        raise NotFoundError(f"Backtest {request_id} does not exist.")
    run = (
        await BacktestRepository(session).get(request.backtest_run_id)
        if request.backtest_run_id is not None
        else None
    )
    return RequestView(request, run)


COMPARED = ("cagr", "sharpe", "sortino", "max_drawdown", "volatility", "avg_turnover")


@dataclass(frozen=True, slots=True)
class Comparison:
    a: RequestView
    b: RequestView
    same_snapshot: bool
    """Different snapshots cover different stocks or periods: compare with care."""
    difference: dict[str, float]
    """b minus a, after costs, for the headline metrics both runs report."""


async def compare(session: AsyncSession, a_id: int, b_id: int) -> Comparison:
    """Two finished runs side by side.

    Raises:
        NotFoundError: either request does not exist.
        InvalidRequestError: either request has not succeeded.
    """
    a, b = await get_request(session, a_id), await get_request(session, b_id)
    run_a, run_b = _finished(a), _finished(b)
    ma, mb = run_a.metrics, run_b.metrics
    difference = {
        name: round(float(mb["strategy"][name]) - float(ma["strategy"][name]), 6)
        for name in COMPARED
        if name in ma["strategy"] and name in mb["strategy"]
    }
    for name in ("excess_cagr", "information_ratio"):
        if name in ma and name in mb:
            difference[name] = round(float(mb[name]) - float(ma[name]), 6)
    return Comparison(a, b, run_a.snapshot_id == run_b.snapshot_id, difference)


def _finished(view: RequestView) -> StoredRun:
    if view.run is None:
        raise InvalidRequestError(
            f"Backtest {view.request.id} is {view.request.status}, not succeeded."
        )
    return view.run
