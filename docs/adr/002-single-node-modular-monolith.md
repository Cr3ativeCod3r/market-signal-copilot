# ADR-002: Single-node modular monolith

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 1 "Distributed Versus Single-Node Systems", p. 19–21, and "Microservices and Serverless", p. 21; ch. 2 "Understanding Load", p. 50

## Context

Distributed systems bring partial failures and operational cost. They pay
off when data or load exceeds one machine, or when many teams need
independent deploys. Back-of-the-envelope load for this project:

- ~520 tickers × 252 sessions × 20 years ≈ **2.6M daily bars**, about 0.5 GB with indexes.
- ~1M news articles per year.
- < 10 API requests/s. The real bottleneck is external rate limits, not our database.
- One developer.

## Decision

A **modular monolith**: one FastAPI service, one worker process, one
PostgreSQL, one Redis, all in `docker-compose.yml`. Module boundaries
(`api/ → services/ → domain/`, `ports/` + `adapters/`) give the separation
that microservices would, without the network in between.

Deliberately not used: microservices, Kafka, replication, sharding,
consensus systems, workflow engines.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Microservices (ingestion, signals, API) | independent scaling and deploys | network calls between modules, distributed failure modes, more infra | one team, small data: the costs come without the benefits |
| Kafka between ingestion and processing | replayable log, many consumers | a cluster to run for one producer and one consumer | outbox + Redis cover the need (ADR-014) |
| Replicated / sharded Postgres | HA, horizontal scale | operational complexity | 2.6M rows fit in RAM; derived data is rebuildable |

## Consequences

- Simple local setup (`make up`) and simple debugging.
- No HA: if the node is down, the API is down. Acceptable for this project.
- Module boundaries must be enforced by code review and architecture tests
  (step 3.05), since there's no network boundary forcing them.

## Evidence

- Stack definition: `docker-compose.yml`
- Query plans on the full dataset: `TODO(measure)` M1 (step 1.21, `docs/perf/`)

## Revisit when

- Intraday or tick data is added (hundreds of millions of rows), or
- more than one team works on the system, or
- an availability target beyond single-node is required.
