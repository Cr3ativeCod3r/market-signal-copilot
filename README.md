# market-signal-copilot

A risk and position-sizing engine for US stocks: it forecasts volatility, sizes positions, and reports honestly which signals work and which don't.

> **Built on the ideas of [*Designing Data-Intensive Applications*](https://dataintensive.net/) (2nd ed., Kleppmann & Riccomini).**
> Every major design decision in this project traces back to a specific chapter of the book. Each one is recorded in an Architecture Decision Record together with the alternatives considered and the evidence (test, metric or script) that it works. The full mapping lives in [`DDIA_PLAYBOOK.md`](DDIA_PLAYBOOK.md).

> [!NOTE]
> **Status: in development (M0–M5 of M8 done).** Built and tested: resilient ingestion of prices, news, SEC 8-K events and FRED macro vintages into a bitemporal store, FinBERT sentiment, a point-in-time feature store, daily signals (rule-based baseline and calibrated LightGBM), a volatility forecasting model, reproducible walk-forward backtests, and risk and position size on every signal. The API and the UI are still planned (see [Roadmap](#roadmap)).

## How this project evolved

The plan was to predict which stocks beat the market. The measurements said otherwise, so the project changed course. Each turn is written up in the [engineering journal](docs/engineering-journal.md) with the numbers that caused it:

- **The return model lost to a simple rule and to SPY** (9.6% vs 12.1% vs 13.4% a year, after costs). A leakage control test showed the harness was sound, so the result was real ([backtest](docs/results/backtest.md)).
- **A selection protocol fixed in advance found no return model worth keeping.** Six variants, every one recorded; none had a rank IC distinguishable from noise (best t-stat 1.1), so none was selected and the 2023+ holdout was never opened ([model selection](docs/results/ml-research.md)). An earlier run that had picked one was traced to an overstated t-stat and fixed before the holdout ([run 1](docs/results/ml-research-run1.md)).
- **Volatility can be forecast, so ML now forecasts risk.** On 1.18M out-of-sample forecasts the model's QLIKE is 0.515, against 0.737 for trailing volatility and 0.638 for EWMA. It beats trailing volatility significantly but is statistically tied with EWMA, which stays as fallback and benchmark ([results](docs/results/volatility.md), [ADR-020](docs/adr/020-forecast-risk-not-returns.md)).

## How DDIA shapes the design

The core thesis: **raw market data is an immutable, bitemporal system of record. Features, signals and backtests are derived data that can be rebuilt deterministically at any time. Everything that touches the network is treated as unreliable.**

| DDIA idea | Problem in this project | Design decision | ADR |
|---|---|---|---|
| Systems of record vs derived data (ch. 1) | Signal logic changes often, while provider APIs have tight rate limits | Append-only `raw` schema. `copilot rebuild` drops and rebuilds `derived` with zero network calls and checks a content digest | [001](docs/adr/001-system-of-record-vs-derived-data.md) |
| Event time vs processing time (ch. 12) | **Look-ahead bias**: a backtest that "knows" news or price corrections before they were published | Bitemporal model (`event_time` + `known_at`). Every feature is computed point-in-time through the as-of readers, verified by property-based tests and an import-linter contract | [006](docs/adr/006-bitemporal-point-in-time.md) |
| Straggler events and corrections (ch. 12) | Macro data is revised. News and bars arrive late | Features carry a knowledge cutoff. ALFRED vintages are used per session. Late data appends a corrected feature version, never an overwrite | [019](docs/adr/019-knowledge-cutoff-and-vintages.md) |
| Retry storms, circuit breakers, token buckets (ch. 2) | Free data APIs allow as little as 25–1000 requests per day | Per-provider token bucket in Redis, backoff with jitter, circuit breaker, provider fallback chain. `/explain` sheds load: over the cap, 503 + `Retry-After` at once | [005](docs/adr/005-overload-protection.md) |
| Network calls are not function calls (ch. 5, 9) | Timeouts with unknown outcomes, partial failures | Explicit timeouts, typed transient/permanent errors, retries for idempotent calls only | [004](docs/adr/004-network-failures.md) |
| Percentiles and tail latency amplification (ch. 2) | One slow upstream call slows the whole user request | No external API on a user request path. SLOs defined at p95/p99 | [003](docs/adr/003-nonfunctional-requirements.md) |
| End-to-end idempotency (ch. 13) | Double clicks and retries starting duplicate backtests | `Idempotency-Key` created when the form opens in React, enforced by a `UNIQUE` constraint in Postgres. A browser test caught a double click getting past the disabled button; the key still made it one backtest | [008](docs/adr/008-idempotent-writes.md) |
| Lost updates and compare-and-set (ch. 8) | Two tabs saving the same watchlist, one silently erasing the other | Version as `ETag`, `If-Match` required, `UPDATE ... WHERE version = ...`; on 412 the UI shows both versions and lets the user choose | [013](docs/adr/013-optimistic-concurrency.md) |
| Leases and fencing tokens (ch. 9) | A paused "zombie" worker overwriting newer results | Redis lease + monotonically increasing fencing token checked by the database | [011](docs/adr/011-leases-and-fencing.md) |
| Batch: immutable inputs, deterministic outputs (ch. 11) | Backtests that can't be reproduced | Backtest = pure function of a content-addressed Parquet snapshot, config, code version and seed. Results cached by that key, never overwritten | [009](docs/adr/009-deterministic-batch.md) |
| Materialized views (ch. 12) | The signals screen needs one fast read, not five joins | `derived.signal_dashboard`, refreshed `CONCURRENTLY` after each signal run | — |
| Outbox instead of dual writes (ch. 12) | "New signals" must reach the UI even if the worker crashes right after committing | The event row commits in the same transaction as the refreshed view. `/v1/events` tails the outbox over SSE from `Last-Event-ID`: at-least-once, no relay | [014](docs/adr/014-transactional-outbox.md) |
| Encoding and evolution (ch. 5) | Data outlives code. Provider formats change | Raw payloads stored with a parser version, additive-only `/v1` API, expand/contract migrations, OpenAPI contract check in CI | [010](docs/adr/010-schema-evolution.md) |
| Accountability for predictions (ch. 14) | A backtest tuned until it looks good is noise reported as skill | Model selection rule fixed in advance, every trial recorded, holdout opened once. ML forecasts volatility, where it measurably works, instead of returns | [020](docs/adr/020-forecast-risk-not-returns.md) |
| Doing the right thing (ch. 14) | An LLM writes fluent numbers it never saw | A free local model may only quote deterministic tool outputs; a grounding check lists every number it cannot trace, and the answer has a fixed, validated shape | [018](docs/adr/018-llm-grounding-and-ethics.md) |
| Timeliness vs integrity (ch. 13) | Free data is late or wrong sometimes | Integrity enforced by DB constraints and quarantine. Staleness shown explicitly in the API. Nightly audit (missing sessions, unadjusted splits, sources that disagree) at `/v1/admin/data-quality` | [016](docs/adr/016-integrity-and-quarantine.md) |

Ten more ideas, the evidence required for each, and the milestone where it lands are in [`DDIA_PLAYBOOK.md`](DDIA_PLAYBOOK.md).

## Planned capabilities

Implemented so far:

- **Daily signals** per stock: a momentum + sentiment baseline and a calibrated LightGBM probability of beating SPY over 5 sessions, each traceable to the exact feature row it came from. Only S&P 500 members of that session are scored. When the model has had no edge in its recent calibration window, calibration gives every stock the same probability (the base rate) and the job logs a warning instead of inventing a ranking. On the latest session in our data that is the case, so the model's book is all cash.
- **Walk-forward backtests** with transaction costs, always next to buy-and-hold SPY. [Measured results](docs/results/backtest.md): on 50 large caps (2015–2025, after costs) LightGBM returned 9.6% a year, the baseline 12.1%, SPY 13.4%. Neither beats the benchmark, and the report says so.
- **Volatility forecasts** per stock over the next 21 sessions (LightGBM on log volatility), always reported next to trailing and EWMA volatility ([results](docs/results/volatility.md)). This is the input for position sizing.
- **Risk and position size on every signal**: volatility-targeted weight (model forecast, EWMA fallback), limited by a capped fractional Kelly where the model gives a probability; historical VaR and CVaR; an ATR stop and the drawdown at it; caps per position, per sector and in total. The database rejects a signal stored without a weight.

- **LLM explanations**, streamed over SSE (`POST /v1/explain`): the service reads four read-only tools and a free local model (Ollama, `qwen3:4b`) writes a thesis, risks and invalidation conditions. Every number in the answer is checked against the tool outputs, and the ones it can't trace are listed. On 12 real cases: 12/12 valid answers, 11/12 fully grounded (151 of 152 numbers), first token after 2.6 s (p50) on a laptop. The first version took 3 minutes; the measurements that got it down, and the trade they forced, are in ADR-018 ([evaluation](docs/ml/grounding-eval.md), [ADR-018](docs/adr/018-llm-grounding-and-ethics.md)).
- **REST API** for tickers and bars (with staleness), signals (cursor pages), idempotent backtests, watchlists with ETags, change notifications over SSE (`/v1/events`) and the nightly data quality report (`/v1/admin/data-quality`).

- **Web app** (React, TypeScript strict): the signals screen with a staleness badge, a ticker page (candles with the signal and its stop, the risk ledger, news, and the explanation with every number marked by where it came from), backtests next to SPY, watchlists with conflict handling, the data quality report, and live refresh when the worker publishes a new session. Types are generated from the API's OpenAPI document, and CI fails on a breaking API change.

## Architecture

```
  React + TypeScript (Vite, TanStack Query)
        │  REST /v1 + SSE   (types generated from OpenAPI)
        ▼
  FastAPI modular monolith
    api/ → services/ → domain/ (pure, no I/O)
              │
        ports (Protocol) ── adapters: Tiingo · yfinance · Finnhub · SEC EDGAR · FRED · Ollama
        │                   │
        ▼                   ▼
  PostgreSQL            Redis                Worker (ARQ)
  raw.*     (append-only, bitemporal)        scheduled ingestion
  derived.* (rebuildable, with lineage)      feature + signal pipelines
  ops.*     (jobs, fencing, outbox)          FinBERT scoring, backtests
                                             → Parquet snapshots + DuckDB
```

A single node on purpose ([ADR-002](docs/adr/002-single-node-modular-monolith.md)). About 520 tickers (S&P 500 + SPY + sector ETFs) × 20 years of daily bars is roughly 2.6M rows, which one PostgreSQL instance handles comfortably. The bottleneck is external API rate limits, not the database.

## Quick start

Requires Docker and [uv](https://docs.astral.sh/uv/). Copy `backend/.env.example` to `backend/.env` and set `COPILOT_CONTACT_USER_AGENT` to a value with your contact details: Wikipedia and SEC EDGAR refuse requests without one. No API key is needed for prices (yfinance is the fallback). News and macro need free Finnhub and FRED keys.

```bash
make up && make migrate                      # Postgres, Redis, API on :8000
cd backend
uv run copilot universe load                 # S&P 500 members, past and present, plus ETFs
uv run copilot ingest backfill --from 2023-01-01 --tickers AAPL,MSFT,SPY
uv run copilot features build --from 2024-01-02
uv run copilot snapshot export --from 2024-01-02 --tickers AAPL,MSFT   # prints the snapshot id
uv run copilot rebuild --from 2024-01-02     # drop + rebuild derived data offline: "(identical)"
```

Explanations need [Ollama](https://ollama.com) running locally with a tool-calling model: `ollama pull qwen3:4b` (free, about 2.5 GB). Everything else works without it.

Web app: `make web`, then open http://localhost:5173 (it proxies `/v1` to the API on :8000).

A backtest needs about two years of features before its first out-of-sample session: `uv run copilot backtest run --snapshot <id>`. Tests: `make lint` and `make test` (integration tests start containers); web: `make web-lint`, `make web-test`, and `npm run e2e` in `frontend/` for the browser flows.

## Data sources

US market only, by design: a niche the free data ecosystem covers well (official SEC filings, Federal Reserve macro data, deep daily price history). All free tiers. Limits and the reasoning behind each choice are in [`RESEARCH.md`](RESEARCH.md).

| Need | Primary | Fallback |
|---|---|---|
| Daily prices (NYSE, Nasdaq) | Tiingo | yfinance |
| News | Finnhub | Marketaux |
| Fundamentals and 8-K events | SEC EDGAR | Financial Modeling Prep |
| Macro (rates, CPI, VIX, yield curve) | FRED | — |

## Tech stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL, Redis, ARQ, httpx, tenacity
- **Analytics and ML:** pandas, NumPy, SciPy, scikit-learn, LightGBM, pandera, DuckDB, PyArrow, exchange_calendars
- **AI:** FinBERT (PyTorch, with an ONNX export for torch-free deployment), Ollama with a local open model (tool calling, JSON-schema output), free to run
- **Frontend:** React, TypeScript (strict), Vite, TanStack Query, lightweight-charts
- **Quality:** pytest, hypothesis, testcontainers, respx, Playwright, Vitest, ruff, mypy `--strict`
- **Ops:** Docker Compose, GitHub Actions, structlog, OpenTelemetry, Prometheus

## What this project deliberately does not do

Knowing when *not* to use a tool matters as much as knowing the tool.

| Not used | Why not | When it would be |
|---|---|---|
| Microservices | One team, so module boundaries are enough | Multiple teams with independent deploy cycles |
| Kafka | One producer, one consumer. A transactional outbox is enough | Many consumers, stream replay, CDC into other systems |
| Replication / sharding | ~2.6M rows fit in memory. Derived data is rebuildable | Tick data, HA requirements |
| Temporal | Idempotent steps + job checkpoints in Postgres cover the need | >20 pipelines with DAG dependencies |

## Roadmap

- [x] Data provider research and project selection
- [x] DDIA design playbook
- [x] M0 Foundation: project skeleton, CI, Docker Compose, first ADRs
- [x] M1 Ingestion: providers, rate limiting, fallback, bitemporal storage
- [x] M2 News, SEC 8-K events and FinBERT sentiment ([evaluation](docs/ml/finbert-eval.md), [benchmark](docs/perf/finbert.md))
- [x] M3 Point-in-time features and macro ([feature catalog](docs/features.md))
- [x] M4 Signals and walk-forward backtests ([results](docs/results/backtest.md), [model selection](docs/results/ml-research.md), [volatility](docs/results/volatility.md))
- [x] M5 Risk and position sizing
- [x] M6 API and LLM explanations ([grounding evaluation](docs/ml/grounding-eval.md))
- [x] M7 Web app
- [ ] M8 Load tests, measured results, final docs

## Disclaimer

This is an educational and research project. **It is not investment advice.** Backtested results don't guarantee future performance, and free market data can be delayed, incomplete or wrong.

---

Contributor and agent conventions are in [`CLAUDE.md`](CLAUDE.md).
