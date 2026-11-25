# ADR-004: Treat every provider call as an unreliable network call

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 5 "The problems with remote procedure calls", p. 182–183; ch. 9 "Unreliable Networks", p. 347, and "Timeouts and Unbounded Delays", p. 352

## Context

Five free providers, each with its own failure style: Tiingo returns HTTP
codes, yfinance raises untyped library exceptions, Wikipedia returns 403
without contact details. A call can also time out with an unknown outcome.
If each caller handled these ad hoc, retry and fallback logic would be
inconsistent and wrong in subtle ways.

## Decision

- Adapters translate every failure into a typed error
  (`backend/src/copilot/ports/errors.py`): **transient** (`ProviderTimeout`,
  `ProviderUnavailable`, `ProviderRateLimited`) or **permanent**
  (`ProviderNotFound`, `ProviderDataInvalid`, `ProviderAuthError`).
- HTTP mapping lives in one function (`infra/http.py`). Every client has an
  explicit connect/read timeout. The library default is never used.
- Only idempotent reads are retried (all provider calls are GETs).
- Parsing is a pure function of the payload, separate from fetching.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Let `httpx`/library exceptions propagate | no code | callers parse status codes; yfinance errors untyped | retry decisions would be scattered and inconsistent |
| One generic `ProviderError` | simpler hierarchy | can't tell "retry later" from "never works" | permanent errors would be retried, wasting budget |

## Consequences

- Retry, circuit breaker and fallback logic work on categories, not HTTP details.
- New adapters must map their failures, which is small, reviewed code.

## Evidence

- `backend/tests/unit/test_http.py` (timeouts, 429 with Retry-After, 401, 404, 5xx, bad JSON)
- `backend/tests/unit/test_tiingo.py`, `backend/tests/unit/test_yahoo.py`
- `backend/tests/unit/test_provider_errors.py`

## Revisit when

- A provider offers a streaming or push API (different failure model).
