import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.infra.db import create_session_factory
from copilot.infra.tables import job_runs
from copilot.jobs.runner import JobContext, JobRunner, RunOutcome, Step


class Recorder:
    def __init__(self, crash_on: str | None = None) -> None:
        self.calls: list[str] = []
        self.crash_on = crash_on

    def step(self, name: str) -> Step:
        async def fn(ctx: JobContext) -> None:
            if name == self.crash_on:
                self.crash_on = None  # crash only once, like a killed process
                raise RuntimeError("worker killed")
            self.calls.append(name)
            ctx.state[name] = len(self.calls)

        return Step(name, fn)


async def test_resumes_after_crash_without_repeating_steps(engine: AsyncEngine) -> None:
    runner = JobRunner(create_session_factory(engine))
    rec = Recorder(crash_on="store")
    steps = [rec.step("fetch"), rec.step("store"), rec.step("derive")]
    key = uuid.uuid4().hex

    with pytest.raises(RuntimeError, match="worker killed"):
        await runner.run("ingest", key, steps)
    assert rec.calls == ["fetch"]

    assert await runner.run("ingest", key, steps) is RunOutcome.SUCCEEDED
    assert rec.calls == ["fetch", "store", "derive"]  # fetch not repeated

    async with engine.connect() as conn:
        row = (await conn.execute(select(job_runs).where(job_runs.c.partition_key == key))).one()
    assert (row.status, row.attempt) == ("succeeded", 2)
    assert row.checkpoint["state"] == {"fetch": 1, "store": 2, "derive": 3}


async def test_succeeded_partition_is_skipped(engine: AsyncEngine) -> None:
    runner = JobRunner(create_session_factory(engine))
    rec = Recorder()
    key = uuid.uuid4().hex

    await runner.run("ingest", key, [rec.step("a")])
    outcome = await runner.run("ingest", key, [rec.step("a")])

    assert outcome is RunOutcome.SKIPPED
    assert rec.calls == ["a"]
