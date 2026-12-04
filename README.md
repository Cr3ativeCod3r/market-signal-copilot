# market-signal-copilot

A signal, risk and position-sizing engine for US stocks, built to test one question: can free data and ML beat the S&P 500?

> **Built on the ideas of [*Designing Data-Intensive Applications*](https://dataintensive.net/) (2nd ed., Kleppmann & Riccomini).**
> Every major design decision traces back to a specific chapter of the book and is recorded in an Architecture Decision Record, together with the alternatives considered and the evidence (test, metric or script) that it works. The full mapping is in [`DDIA_PLAYBOOK.md`](DDIA_PLAYBOOK.md).

> [!WARNING]
> **Status: failed proof of concept.** The trading idea didn't work. Over 2015–2025, after costs, the ML strategy returned **9.6% a year**, a simple rule **12.1%**, and just holding SPY **13.4%**. No return model I tested beat chance. Using these signals would have earned less than buying the index and doing nothing.
>
> The software does work: it runs end to end, has tests, and measures its own failure honestly. That engineering is what this repository has to show. **Not investment advice.**

[[`Roadmap`](#roadmap-what-was-done-in-order)] [[`Results`](#the-result-it-did-not-beat-the-market)] [[`What worked`](#what-did-work)] [[`Screens`](#screens)] [[`DDIA design`](#how-ddia-shapes-the-design)] [[`Quick start`](#quick-start)] [[`Engineering journal`](docs/engineering-journal.md)] [[`ADRs`](docs/adr/)]

![Project map. Build the data system (M0 to M3): foundation, ingestion, news sentiment and point-in-time features, all worked. Test the idea (M4): predicting returns failed, ML 9.6% a year against SPY 13.4%; a deliberate leak proved the test itself honest; a wider search of 6 models found none better than noise; the pivot to forecasting volatility worked. Ship what works (M5 to M7): risk and sizing, grounded LLM explanations and the web app worked; M8 load tests are planned. Verdict: the goal of beating the market was not reached, so this is a failed proof of concept, but it is a data system that measures itself honestly.](docs/img/project-map.svg)

## In 30 seconds

| Question | Answer |
|---|---|
| What is it? | A pipeline that pulls free US market data, news and macro data, rates every S&P 500 stock daily, sizes a position by risk, and explains each rating with a local LLM. It comes with a web app. |
| Did it make money? | **No.** Both strategies trailed buy-and-hold SPY after costs ([backtest](docs/results/backtest.md)). |
| Did anything work? | Yes. ML forecasts **volatility** clearly better than trailing volatility, the LLM's answers can be checked number by number, and every derived table rebuilds byte-identically offline. |
| Why keep it public? | It shows how to build a data-intensive system that can't fool itself: point-in-time data, reproducible backtests, a model-selection protocol fixed in advance, and a holdout that was never opened because nothing earned it. |

## Roadmap: what was done, in order

Every step follows the same loop: **ask a question, measure, decide, and write the decision down** (an [ADR](docs/adr/) or a [journal entry](docs/engineering-journal.md)). Failed steps stay in the record.

| # | Step | Question | Outcome | Details |
|---|---|---|---|---|
| M0 | Foundation | How should a solo, data-heavy app be structured? | ✅ One modular monolith, CI from day one, every decision written as an ADR | [ADR-002](docs/adr/002-single-node-modular-monolith.md) |
| M1 | Ingestion | Can free, rate-limited APIs feed it reliably? | ✅ Token buckets, retries, fallbacks, append-only raw log. A crashed backfill resumed from its checkpoint | [journal §6](docs/engineering-journal.md#6-free-data-has-edges-you-only-find-by-running-it-m4) |
| M2 | News sentiment | Can FinBERT run on a laptop? | ✅ Yes. The "faster" ONNX path was 3× slower, so PyTorch stays | [benchmark](docs/perf/finbert.md) |
| M3 | Point-in-time features | Can future data leak into the past? | ✅ No: bitemporal reads plus property tests. An offline rebuild gives an identical digest | [ADR-006](docs/adr/006-bitemporal-point-in-time.md) |
| M4 | Predict returns | Can ML beat a simple rule and SPY? | ❌ ML 9.6% a year, rule 12.1%, SPY 13.4% | [backtest](docs/results/backtest.md) |
| M4 | Test the test | Is the bad result a bug? | ✅ No. A deliberately leaked future price shows up immediately (IR 16–47) | [journal §4](docs/engineering-journal.md#4-the-first-backtest-the-model-lost-to-a-simple-rule-m4) |
| M4 | Wider model search | Does any of 6 variants work, with the rule fixed first? | ❌ None beat noise. The holdout was never opened | [model selection](docs/results/ml-research.md) |
| M4 | Pivot | Can ML forecast risk instead? | ✅ Yes, clearly better than trailing volatility | [volatility](docs/results/volatility.md) |
| M5 | Risk and sizing | How much to hold, and what could go wrong? | ✅ Size, bad-day loss and stop on every signal | [ADR-020](docs/adr/020-forecast-risk-not-returns.md) |
| M6 | API + LLM | Can a free local LLM explain without making numbers up? | ✅ 11 of 12 answers fully grounded | [evaluation](docs/ml/grounding-eval.md) |
| M7 | Web app | Can a non-trader read it? | ✅ Plain words and an "i" next to every figure | [Screens](#screens) |
| M8 | Load tests | Does it hold its SLOs under load? | ⏳ Planned | [NFRs](docs/nfr.md) |

## The result: it did not beat the market

50 large caps, walk-forward out of sample from 2015-01-09 to 2025-11-24, top 10 stocks rebalanced every 5 sessions, 5 bps costs per unit of turnover. Every number comes from [`scripts/backtest_report.py`](scripts/backtest_report.py) on a fixed snapshot and is reproducible ([full report](docs/results/backtest.md)).

| After costs | LightGBM | Simple rule | SPY buy & hold |
|---|---|---|---|
| Annual return (CAGR) | 9.6% | 12.1% | **13.4%** |
| Sharpe | 0.65 | 0.70 | **0.80** |
| Max drawdown | -35.6% | **-31.3%** | -33.7% |
| Excess return vs SPY | -3.9% / yr | -1.3% / yr | n/a |

Why it failed, in the order it was found ([engineering journal](docs/engineering-journal.md)):

1. **The model lost to the simple rule it was meant to beat.** Its probabilities were well calibrated (ECE 0.030), but with a Brier score of 0.251 they barely moved away from 50%. The features carry almost no information about 5-day relative returns.
2. **The harness isn't the problem.** A leakage-control test shows the same pipeline would report an information ratio above 5 if a future price leaked into a feature. Dull numbers are what an honest pipeline on public daily data produces.
3. **Searching harder didn't help.** A selection protocol fixed in advance tried six variants and recorded every one. None had a rank IC distinguishable from noise (best t-stat 1.1), so none was selected and the 2023+ holdout stayed sealed ([model selection](docs/results/ml-research.md)).

Known limits that make even these numbers optimistic: survivorship bias (the 50 stocks were picked today), no news or macro in this run, and prices as they are known today rather than as first published ([limitations](docs/results/backtest.md#limitations)).

## What did work

| Piece | Evidence |
|---|---|
| **Volatility forecasting.** ML predicts risk better than trailing volatility. This became the input for position sizing. | QLIKE 0.515 vs 0.737 (trailing) and 0.638 (EWMA) on 1.18M out-of-sample forecasts. Statistically tied with EWMA, which stays as the fallback ([results](docs/results/volatility.md), [ADR-020](docs/adr/020-forecast-risk-not-returns.md)) |
| **Grounded LLM explanations.** A free local model (Ollama, `qwen3:4b`) explains a signal and may quote only numbers that deterministic tools returned. | 12/12 valid answers, 11/12 fully grounded (151 of 152 numbers traced), first token after 2.6 s p50 on a laptop ([evaluation](docs/ml/grounding-eval.md), [ADR-018](docs/adr/018-llm-grounding-and-ethics.md)) |
| **Reproducible derived data.** `copilot rebuild` drops every derived table and rebuilds it from the raw log with zero network calls. | 165,520 feature rows reproduced with an identical digest ([benchmark](docs/perf/rebuild.md)) |
| **Sentiment at laptop speed.** FinBERT scores news headlines. | PyTorch 69 sentences/s vs ONNX 22 on Apple M2, so the "faster" ONNX path lost ([benchmark](docs/perf/finbert.md)) |

## Screens

The web app is written for someone who has never traded: plain labels, and an "i" next to every figure that says what it shows and how to read it.

![Signals screen: each S&P 500 stock with a plain-language outlook, suggested position size and bad-day loss](docs/img/signals.png)

<details>
<summary><b>Ticker page</b>: plain-words summary, candles with the safety exit, risk ledger</summary>

![Ticker page for AAPL: a plain-language summary, a 12-month candle chart with the stop price, and the signal's risk figures](docs/img/ticker.png)

</details>

<details>
<summary><b>Data quality</b>: the nightly audit lists bad or missing prices instead of hiding them</summary>

![Data quality page: counts of missing sessions, suspicious jumps and provider disagreements, with the affected stocks](docs/img/data-quality.png)

</details>

Also in the app: backtests next to SPY (idempotent, so a double click runs one test), watchlists with edit-conflict handling, and live refresh when a new session lands.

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

Ten more ideas, the evidence required for each, and the milestone where each lands are in [`DDIA_PLAYBOOK.md`](DDIA_PLAYBOOK.md).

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

It runs on a single node on purpose ([ADR-002](docs/adr/002-single-node-modular-monolith.md)). About 520 tickers × 20 years of daily bars is roughly 2.6M rows, which one PostgreSQL instance handles comfortably. The bottleneck is external API rate limits, not the database.

**Deliberately not used:**

| Not used | Why not | When it would be |
|---|---|---|
| Microservices | One team, so module boundaries are enough | Multiple teams with independent deploy cycles |
| Kafka | One producer, one consumer. A transactional outbox is enough | Many consumers, stream replay, CDC into other systems |
| Replication / sharding | ~2.6M rows fit in memory. Derived data is rebuildable | Tick data, HA requirements |
| Temporal | Idempotent steps + job checkpoints in Postgres cover the need | >20 pipelines with DAG dependencies |

## Quick start

Requires Docker, [uv](https://docs.astral.sh/uv/) and Node 22. Optional: [Ollama](https://ollama.com) for explanations.

**1. Start the stack** (Postgres, Redis, API on `:8000`, worker):

```bash
make up && make migrate
curl -s localhost:8000/health/ready
# {"status":"ok","checks":{"database":"ok","redis":"ok"}}
```

**2. Load some data.** Copy `backend/.env.example` to `backend/.env` first and set `COPILOT_CONTACT_USER_AGENT` to a value with your contact details, because Wikipedia and SEC EDGAR refuse requests without one. Prices need no API key (yfinance is the fallback). News and macro data need free Finnhub and FRED keys.

```bash
cd backend
uv run copilot universe load                 # S&P 500 members, past and present, plus ETFs
uv run copilot ingest backfill --from 2023-01-01 --tickers AAPL,MSFT,SPY
uv run copilot features build --from 2024-01-02
uv run copilot snapshot export --from 2024-01-02 --tickers AAPL,MSFT   # prints the snapshot id
uv run copilot rebuild --from 2024-01-02     # drop + rebuild derived data offline: "(identical)"
```

A backtest needs about two years of features before its first out-of-sample session: `uv run copilot backtest run --snapshot <id>`.

**3. Open the web app:**

```bash
make web    # http://localhost:5173, proxies /v1 to the API
```

**4. Optional, explanations:** `ollama pull qwen3:4b` (free, about 2.5 GB). Everything else works without it.

**Checks:** `make lint` and `make test` for the backend (integration tests start containers through testcontainers); `make web-lint`, `make web-test` and `npm run e2e` (in `frontend/`) for the web app. CI also builds the Docker image and starts the full stack.

## Data sources

US market only, by design. Free tiers only. Limits and reasoning are in [`RESEARCH.md`](RESEARCH.md).

| Need | Primary | Fallback |
|---|---|---|
| Daily prices (NYSE, Nasdaq) | Tiingo | yfinance |
| News | Finnhub | Marketaux |
| Fundamentals and 8-K events | SEC EDGAR | Financial Modeling Prep |
| Macro (rates, CPI, VIX, yield curve) | FRED | — |

## Tech stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL, Redis, ARQ, httpx, tenacity
- **Analytics and ML:** pandas, NumPy, SciPy, scikit-learn, LightGBM, pandera, DuckDB, PyArrow, exchange_calendars
- **AI:** FinBERT (PyTorch, with an ONNX export for torch-free deployment), Ollama with a local open model (tool calling, JSON-schema output)
- **Frontend:** React, TypeScript (strict), Vite, TanStack Query, lightweight-charts
- **Quality:** pytest, hypothesis, testcontainers, respx, Playwright, Vitest, ruff, mypy `--strict`
- **Ops:** Docker Compose, GitHub Actions, structlog, OpenTelemetry, Prometheus

## Disclaimer

This is an educational and research project, and **it is not investment advice.** Its own backtests show it would have underperformed the index. Past results don't guarantee future performance, and free market data can be delayed, incomplete or wrong.

---

Contributor and agent conventions are in [`CLAUDE.md`](CLAUDE.md).
