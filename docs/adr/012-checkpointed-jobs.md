# ADR-012: Checkpointed job runner instead of a workflow engine

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 5 "Durable Execution and Workflows", p. 187–189

## Context

Backfills run for many minutes and fetch hundreds of symbols. A crash
halfway must not restart from zero (wasting API budget) or leave gaps.

## Decision

- `JobRunner` (`backend/src/copilot/jobs/runner.py`) runs a pipeline as a
  list of small idempotent steps (symbol batches of 25) and records each
  completed step in `ops.job_runs.checkpoint`. A rerun resumes after the
  last completed step. A succeeded partition is skipped.
- ARQ (on Redis) executes jobs. Postgres is the source of truth for job state.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Temporal / Restate (durable execution) | replay, visibility, retries built in | a cluster to run; activities must still be idempotent | one pipeline type does not justify it (ADR-002) |
| Airflow / Dagster | DAGs, backfill UI | heavy for a handful of jobs | same |
| Plain cron, no checkpoints | simplest | crash = restart from zero | wastes the API budget |

## Consequences

- Steps must be idempotent. That's already true for the writer.
- No UI for job history beyond SQL and logs.

## Evidence

- `backend/tests/integration/test_job_runner.py::test_resumes_after_crash_without_repeating_steps`

## Revisit when

- More than ~20 pipelines, DAG dependencies between them, or a need for a backfill UI.
