# ADR-003: Percentile SLOs and no external calls on the request path

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 2 "Describing Performance", p. 37–42 ("Average, Median, and Percentiles", tail latency amplification)

## Context

The API combines data from up to five external providers (prices, news,
filings, macro, LLM). Free tiers are slow and rate-limited (Tiingo: 50
requests/hour). If a user request fanned out to several providers, the
slowest one would set the response time: one slow backend call makes the
whole request slow, and the more calls per request, the likelier that is.
Averages would hide this, because a few very slow requests barely move
the mean.

## Decision

- Targets are written down as percentiles in [`docs/nfr.md`](../nfr.md)
  (e.g. `GET /v1/signals` p95 < 150 ms, p99 < 400 ms).
- **No external data API on a user request path.** The worker ingests and
  precomputes. The API only reads our PostgreSQL. `/explain` (LLM) is the
  one exception, so it streams over SSE, has its own time-to-first-token
  SLO and is load-shed.
- Latency is recorded as Prometheus histograms, not averages.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Fetch from providers on demand, cache in Redis | always "fresh" data, less storage | p99 bound to the slowest provider; burns the 50 req/h budget on traffic | violates both the latency SLO and the rate budget |
| Average latency as the target | simple to compute | hides tail latency users actually feel | wrong metric |
| Precompute everything including LLM explanations | flat latency | LLM cost for explanations nobody reads; stale text | on-demand + streaming is cheaper and good enough |

## Consequences

- Freshness becomes a separate, explicit property (`data_as_of`,
  `staleness` in responses) instead of an implicit one.
- The worker and its schedule become critical, so they need monitoring.
- Requires load testing to prove the targets. That's an M8 deliverable.

## Evidence

- SLO table: [`docs/nfr.md`](../nfr.md)
- Load test with p50/p95/p99: `TODO(measure)` M8, `docs/perf/load-test.md`
- Latency histograms: `TODO` M1 (step 1.19, Prometheus metrics)

## Revisit when

- Real-time or intraday data is needed (precompute-only no longer fits), or
- measured p99 exceeds the target on the precomputed path.
