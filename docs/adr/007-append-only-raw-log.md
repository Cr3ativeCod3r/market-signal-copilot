# ADR-007: Append-only raw tables instead of full event sourcing

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 3 "Event Sourcing and CQRS", p. 101; ch. 12 "State, Streams, and Immutability", p. 508; ch. 4 "Materialized Views and Data Cubes", p. 143

## Context

We want what an immutable log gives (auditability, reproducibility,
rebuildable read models) without adopting an event-sourcing framework
for what is essentially one write model: provider facts.

## Decision

- `raw.price_bars` (and later news, macro) are append-only. The writer
  never issues UPDATE or DELETE on them.
- `raw.instruments` is the exception: a dimension table upserted by symbol
  (it describes the universe, not market facts).
- Read-optimized shapes are derived: point-in-time reads now, and a
  materialized `signal_dashboard` view later (step 4.13).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Full event sourcing (event store, projections, replays) | textbook CQRS | new infra and concepts for one write model | overkill (see ADR-002) |
| Mutable tables + audit trigger | familiar | history lives in a side table nobody queries | point-in-time reads would be awkward |

## Consequences

- Storage grows with revisions, which is acceptable at this scale.
- "Current" values require a latest-version query, served by the
  `price_bars_point_in_time` index.

## Evidence

- `backend/src/copilot/ingestion/writer.py` (inserts only)
- `backend/tests/integration/test_bar_writer.py`

## Revisit when

- Several independent consumers need the change stream (then publish it via an outbox or CDC).
