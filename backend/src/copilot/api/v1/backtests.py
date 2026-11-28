"""Backtests: submitted idempotently, run by the worker, read back by id."""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, Field

from copilot.api.deps import IdempotencyKey, SessionDep, SettingsDep
from copilot.backtest.run import BacktestConfig
from copilot.repositories.backtest_requests import StoredRequest
from copilot.services.backtest_requests import RequestView, compare, get_request, submit

router = APIRouter(prefix="/v1/backtests", tags=["backtests"])


class BacktestCreate(BaseModel):
    snapshot_id: str = Field(pattern=r"^[0-9a-f]{16}$", description="Content id of a snapshot.")
    strategy: Literal["lgbm", "baseline"] = "lgbm"
    top_n: int = Field(default=10, ge=1, le=50, description="Stocks held per rebalance.")
    seed: int = Field(default=0, ge=0)


class BacktestRequest(BaseModel):
    id: int
    status: Literal["queued", "running", "succeeded", "failed"]
    snapshot_id: str
    strategy: str
    top_n: int
    seed: int
    backtest_run_id: int | None = Field(description="Set when the run succeeded.")
    error: str | None
    attempts: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, r: StoredRequest) -> "BacktestRequest":
        return cls(
            id=r.id,
            status=r.status,  # type: ignore[arg-type]  # constrained by a CHECK in the schema
            snapshot_id=r.snapshot_id,
            strategy=r.config["strategy"],
            top_n=r.config["top_n"],
            seed=r.seed,
            backtest_run_id=r.backtest_run_id,
            error=r.error,
            attempts=r.attempts,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={422: {"description": "Invalid body, unknown snapshot, or a reused key"}},
)
async def create_backtest(
    body: BacktestCreate,
    idempotency_key: IdempotencyKey,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> BacktestRequest:
    """Queue a backtest. Sending the same key again returns the same request.

    The response is 202: the worker runs it. Follow ``Location`` to see its
    status. A replay carries ``Idempotent-Replayed: true``.
    """
    submission = await submit(
        session,
        Path(settings.snapshot_dir),
        idempotency_key=idempotency_key,
        snapshot_id=body.snapshot_id,
        config=BacktestConfig(strategy=body.strategy, top_n=body.top_n),
        seed=body.seed,
    )
    response.headers["Location"] = f"/v1/backtests/{submission.request.id}"
    if not submission.created:
        response.headers["Idempotent-Replayed"] = "true"
    return BacktestRequest.of(submission.request)


class BacktestResult(BaseModel):
    run_id: int
    cache_key: str = Field(description="Same key, same result: snapshot, config, code, seed.")
    code_version: str
    config: dict[str, Any]
    metrics: dict[str, Any] = Field(
        description="After costs, next to buy-and-hold of the benchmark. Not investment advice."
    )


class BacktestDetail(BacktestRequest):
    result: BacktestResult | None = Field(description="Present once the run succeeded.")

    @classmethod
    def of_view(cls, view: RequestView) -> "BacktestDetail":
        run = view.run
        result = (
            BacktestResult(
                run_id=run.id,
                cache_key=run.cache_key,
                code_version=run.code_version,
                config=run.config,
                metrics=run.metrics,
            )
            if run is not None
            else None
        )
        return cls(**BacktestRequest.of(view.request).model_dump(), result=result)


class BacktestComparison(BaseModel):
    a: BacktestDetail
    b: BacktestDetail
    same_snapshot: bool = Field(
        description="False: the runs cover different stocks or periods; compare with care."
    )
    difference: dict[str, float] = Field(description="b minus a for the headline metrics.")


@router.get(
    "/compare",
    responses={404: {"description": "Unknown backtest"}, 422: {"description": "Not finished"}},
)
async def compare_backtests(
    a: Annotated[int, Query(description="Backtest id.")],
    b: Annotated[int, Query(description="Backtest id.")],
    session: SessionDep,
) -> BacktestComparison:
    """Two finished backtests side by side, with b minus a for the headline metrics."""
    result = await compare(session, a, b)
    return BacktestComparison(
        a=BacktestDetail.of_view(result.a),
        b=BacktestDetail.of_view(result.b),
        same_snapshot=result.same_snapshot,
        difference=result.difference,
    )


@router.get("/{backtest_id}", responses={404: {"description": "Unknown backtest"}})
async def get_backtest(backtest_id: int, session: SessionDep) -> BacktestDetail:
    """A backtest request's status and, once it succeeded, its metrics."""
    return BacktestDetail.of_view(await get_request(session, backtest_id))
