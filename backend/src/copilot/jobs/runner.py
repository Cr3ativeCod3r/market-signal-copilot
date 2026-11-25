"""Checkpointed job runner: "durable execution light" (DDIA ch. 5).

A pipeline is a list of small, idempotent steps. After each step the
runner records it in ``ops.job_runs.checkpoint`` (its own transaction).
If the process dies, the next run for the same (pipeline, partition)
resumes after the last completed step instead of starting over. A
partition that already succeeded is skipped.

We deliberately don't use a workflow engine (Temporal, Dagster): see
ADR-012 for the trade-off.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from copilot.infra.tables import job_runs

log = structlog.get_logger()


class RunOutcome(StrEnum):
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"  # already succeeded earlier


@dataclass
class JobContext:
    """Passed to every step. ``state`` survives restarts via the checkpoint."""

    run_id: int
    partition_key: str
    fencing_token: int | None
    state: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    fn: Callable[[JobContext], Awaitable[None]]


class JobRunner:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def run(
        self,
        pipeline: str,
        partition_key: str,
        steps: Sequence[Step],
        *,
        fencing_token: int | None = None,
    ) -> RunOutcome:
        run_id, checkpoint, outcome = await self._start(pipeline, partition_key, fencing_token)
        if outcome is RunOutcome.SKIPPED:
            return outcome

        done: list[str] = checkpoint.get("done", [])
        ctx = JobContext(run_id, partition_key, fencing_token, checkpoint.get("state", {}))
        bound = log.bind(pipeline=pipeline, partition=partition_key, run_id=run_id)
        for step in steps:
            if step.name in done:
                bound.info("step_skipped_already_done", step=step.name)
                continue
            try:
                await step.fn(ctx)
            except Exception as exc:
                await self._finish(run_id, "failed", error=f"{step.name}: {exc!r}")
                bound.warning("step_failed", step=step.name, error=repr(exc))
                raise
            done.append(step.name)
            await self._checkpoint(run_id, {"done": done, "state": ctx.state})
        await self._finish(run_id, "succeeded")
        return RunOutcome.SUCCEEDED

    async def _start(
        self, pipeline: str, partition_key: str, fencing_token: int | None
    ) -> tuple[int, dict[str, Any], RunOutcome | None]:
        async with self._sessions() as s, s.begin():
            last = (
                await s.execute(
                    select(
                        job_runs.c.id, job_runs.c.status, job_runs.c.checkpoint, job_runs.c.attempt
                    )
                    .where(
                        job_runs.c.pipeline == pipeline, job_runs.c.partition_key == partition_key
                    )
                    .order_by(job_runs.c.id.desc())
                    .limit(1)
                )
            ).first()
            if last and last.status == "succeeded":
                return last.id, last.checkpoint, RunOutcome.SKIPPED
            if last:  # resume a failed or interrupted run
                await s.execute(
                    job_runs.update()
                    .where(job_runs.c.id == last.id)
                    .values(
                        status="running",
                        attempt=last.attempt + 1,
                        fencing_token=fencing_token,
                        error=None,
                        finished_at=None,
                    )
                )
                return last.id, last.checkpoint, None
            run_id = (
                await s.execute(
                    job_runs.insert()
                    .values(
                        pipeline=pipeline,
                        partition_key=partition_key,
                        status="running",
                        checkpoint={"done": []},
                        fencing_token=fencing_token,
                    )
                    .returning(job_runs.c.id)
                )
            ).scalar_one()
            return run_id, {"done": []}, None

    async def _checkpoint(self, run_id: int, checkpoint: dict[str, Any]) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                job_runs.update().where(job_runs.c.id == run_id).values(checkpoint=checkpoint)
            )

    async def _finish(self, run_id: int, status: str, error: str | None = None) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                job_runs.update()
                .where(job_runs.c.id == run_id)
                .values(status=status, error=error, finished_at=func.now())
            )
