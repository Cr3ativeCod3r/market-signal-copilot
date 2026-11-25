# ADR-008: Idempotent writes end to end

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 13 "The End-to-End Argument for Databases", p. 562–566 ("Uniquely identifying requests"); ch. 8 "Exactly-Once Message Processing Revisited", p. 334

## Context

Work is retried at many levels: the retry policy, the job runner resuming
a crashed batch, the scheduler firing every 30 minutes, an operator
re-running a backfill, a user double-clicking "Run backtest". Each repeat
must not create duplicates.

## Decision

- **Ingestion:** the writer inserts a bar only if it differs from the
  latest version for (instrument, date, source). The same fetch twice
  writes nothing. Payloads are stored only when something new arrives.
- **Jobs:** a (pipeline, partition) that already succeeded is skipped.
  Backfill partitions are keyed by date range + hash of the symbol set.
- **Instruments:** upsert by symbol, skipping no-op updates.
- **API (M6/M7):** mutating endpoints require an `Idempotency-Key` generated
  by React when a form opens, enforced by a `UNIQUE` constraint
  (steps 6.03, 7.07).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Rely on DB transactions only | built in | a retry after an unknown outcome is a new transaction | duplicates across network hops, the book's exact example |
| Unique constraint over all value columns | no read before write | A→B→A revisions get swallowed | the compare-with-latest approach records them correctly |

## Consequences

- The writer reads before it writes (one query per symbol batch), a small
  cost for correct revisions.
- Concurrency between writers is handled by leases + fencing (ADR-011).

## Evidence

- `backend/tests/integration/test_bar_writer.py::test_rerun_is_idempotent`
- `backend/tests/integration/test_job_runner.py::test_succeeded_partition_is_skipped`
- `backend/tests/integration/test_instruments.py`
- API idempotency: `TODO` M6 (step 6.03)

## Revisit when

- Writes need to be idempotent across multiple databases (then consider an outbox with message IDs).
