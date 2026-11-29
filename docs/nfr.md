# Nonfunctional requirements

Targets the system is designed and tested against. Numbers marked
`TODO(measure)` get filled in from `docs/perf/` once measured (M8).
See [ADR-003](adr/003-nonfunctional-requirements.md).

## Load profile

Load is described by parameters, not adjectives:

| Parameter | Value | Source |
|---|---|---|
| Universe | ~520 US tickers (S&P 500 + SPY + 11 sector ETFs) | `RESEARCH.md` |
| Daily bars stored | ~520 × 252 sessions × 20 years ≈ 2.6M rows | estimate, ADR-002 |
| News stored | ~1M articles per year | estimate |
| API traffic | < 10 requests/s (portfolio project) | assumption |
| External API budget | Tiingo 50/h and 1000/day, Finnhub ~60/min, FMP 250/day | provider docs |

## Service level objectives

| Interface | Metric | Target |
|---|---|---|
| `GET /v1/signals` | latency p95 / p99 | < 150 ms / < 400 ms |
| `GET /v1/tickers/{symbol}/bars` | latency p95 / p99 | < 150 ms / < 400 ms |
| `POST /v1/explain` | time to first token, p95 | < 2 s |
| `POST /v1/explain` | concurrent requests | capped. Excess gets 503 + `Retry-After` |
| Daily EOD data | freshness after NYSE close | < 2 h on 90% of sessions |
| Ingestion | lost sessions when one provider is down | 0 (fallback chain) |

Measured so far:

| Interface | Metric | Measured | Source |
|---|---|---|---|
| `POST /v1/explain` | time to first token, p50 / p95 | 2.6 s / 3.5 s: p95 **misses** the 2 s target (local `qwen3:4b` on a laptop, 12 cases; first version: 178 s / 285 s) | [grounding eval](ml/grounding-eval.md), [ADR-018](adr/018-llm-grounding-and-ethics.md) |

Other values: `TODO(measure)` in M8 (`docs/perf/load-test.md`).

## Rules that follow from the SLOs

1. **No external data API calls on a user request path.** The API reads only
   from our database. Signals are precomputed by the worker. The only
   exception is the LLM in `/explain`, which streams and has its own SLO.
2. **Percentiles, never averages.** Latency is recorded in Prometheus
   histograms per endpoint and per provider.
3. **Freshness is explicit.** Responses carry `data_as_of` and `staleness`
   instead of pretending data is current.
