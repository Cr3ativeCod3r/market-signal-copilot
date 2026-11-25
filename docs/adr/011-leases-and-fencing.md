# ADR-011: Redis leases plus database-enforced fencing tokens

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 9 "Distributed Locks and Leases", p. 373–376 ("Fencing off zombies and delayed requests")

## Context

The scheduler may fire while a previous run is still going, a second
worker replica may start, or a worker may pause (GC, network) longer than
its lease. Two writers on the same partition could interleave and leave
mixed results.

## Decision

- `LeaseManager.acquire` (`backend/src/copilot/jobs/fencing.py`) takes a
  Redis lease (`SET NX PX`) **and** a fencing token from the Postgres
  sequence `ops.fencing_token_seq`.
- Before writing, `check_fence` upserts the token into
  `ops.partition_fence` only if it isn't older than the stored one,
  **in the same transaction as the write**. A stale token raises
  `FencedOffError` and the transaction rolls back.
- Release deletes the lease only if we still own it (Lua compare-and-delete).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Redis lock only (incl. Redlock) | simple, popular | a paused holder can wake up and write after expiry | correctness needs the storage to check tokens |
| Postgres advisory locks | no Redis | session-bound: a broken connection releases silently, and the holder may not notice | same zombie problem |
| Serialize all jobs through one worker | trivially safe | no parallelism, single point of failure | gives up more than needed |

## Consequences

- Every protected write path must call `check_fence` inside its
  transaction. Ingestion does it per symbol write.

## Evidence

- `backend/tests/integration/test_fencing.py::test_stale_lease_holder_is_fenced_off`: A pauses past its TTL, B takes over and writes, A's write is rejected
- `backend/tests/integration/test_fencing.py::test_release_only_deletes_own_lease`

## Revisit when

- Jobs move to a workflow engine that provides fencing itself.
