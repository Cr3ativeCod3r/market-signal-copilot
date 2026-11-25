# ADR-005: Token bucket, jittered retry and circuit breaker per provider

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 2 "When an Overloaded System Won't Recover", p. 37–38 (retry storms, metastable failure, circuit breakers, token buckets, load shedding)

## Context

Free-tier budgets are hard: Tiingo allows 50 requests/hour and 1000/day,
Yahoo throttles an IP for hours when pushed. Several workers may call the
same provider. Naive retries during an outage multiply load (a retry
storm) and burn the daily budget in minutes.

## Decision

Each provider is wrapped (`backend/src/copilot/adapters/resilient.py`) as
**circuit breaker → retry → token bucket → adapter**:

- **Token bucket in Redis** (`infra/rate_limit.py`): one Lua script checks
  and debits all of a provider's buckets atomically, using Redis time, so
  concurrent workers share one budget. Limits are in settings.
- **Retry** (`infra/retry.py`): transient errors only, exponential backoff
  with full jitter, short `Retry-After` honored, long `Retry-After` (> 60 s)
  fails fast.
- **Circuit breaker** (`infra/circuit_breaker.py`): opens after 5 timeouts or
  5xx in a minute, fails fast for 5 minutes, then lets one probe through.
  State in Redis, so all workers see it. Rate limits and 404s don't trip it.
- **Fallback chain**: Tiingo → yfinance. The source that answered is
  recorded on every row.
- **Load shedding** on our own API for `/explain`: M6 (step 6.11).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Per-process in-memory limiter | no Redis round trip | N workers spend N× the budget | violates provider terms |
| Fixed-interval retries, no breaker | simple | synchronized retries amplify outages | exactly the retry storm the book warns about |
| A library (e.g. aiobreaker, pyrate-limiter) | less code | in-process state, no multi-key atomic debit | shared, atomic state is the point |

## Consequences

- Redis becomes a dependency of ingestion (already used for the queue).
- Retries also spend budget. That is intended, since budgets are what matter.

## Evidence

- `backend/tests/integration/test_rate_limit.py`: 50 concurrent calls, 10 tokens, exactly 10 pass
- `backend/tests/integration/test_circuit_breaker.py`: open, half-open probe, shared state
- `backend/tests/integration/test_fallback_chain.py`: primary down for 10 sessions → 10/10 from fallback, primary not called after the breaker opens
- Metrics: `provider_requests_total`, `provider_request_duration_seconds`, `circuit_open`

## Revisit when

- A paid tier removes hard daily budgets, or
- more than ~10 workers contend for one provider (consider a central fetch queue).
