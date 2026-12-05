# market-signal-copilot

I tried to beat the S&P 500 with free data and machine learning. It didn't work, and this repository shows how I proved that.

> **Built on the ideas of [*Designing Data-Intensive Applications*](https://dataintensive.net/) (2nd ed., Kleppmann & Riccomini).**
> Every major design decision traces back to a chapter of the book and is recorded in an Architecture Decision Record with the alternatives and the evidence. The full mapping is in [`DDIA_PLAYBOOK.md`](DDIA_PLAYBOOK.md).

> [!WARNING]
> **Status: failed proof of concept.** After costs, the ML strategy earned **9.6% a year**, a simple rule **12.1%**, and doing nothing (holding SPY) **13.4%**. Because the system was built so it couldn't fool itself, it couldn't hide that either. What's left is the engineering that produced an honest "no". **Not investment advice.**

## In short

- **Situation:** stock-prediction projects usually show great backtests, because they quietly use data that wasn't available yet.
- **Task:** find out honestly whether free data and machine learning can beat simply holding the S&P 500, and build it as a production-grade system.
- **Action:** I built a Python and React system that records when every fact became known, tests each model only on data it could have seen, and fixed the rule for picking a model before seeing any results.
- **Result:** no strategy beat SPY after costs (9.6% vs 13.4% a year), but ML forecasts risk well, so it now sizes positions, and every result can be reproduced.

**Methods:** walk-forward backtesting with an embargo · point-in-time (bitemporal) data · calibrated gradient boosting · volatility forecasting · news sentiment with FinBERT · LLM tool use with a grounding check · idempotency keys · optimistic concurrency (ETag) · leases with fencing tokens · transactional outbox · property-based testing

**Libraries:** FastAPI · Pydantic v2 · SQLAlchemy 2 (async) · Alembic · PostgreSQL · Redis · ARQ · httpx · tenacity · pandas · scikit-learn · LightGBM · DuckDB · PyArrow · exchange_calendars · transformers (FinBERT) · Ollama · React · TypeScript · TanStack Query · lightweight-charts · pytest · hypothesis · testcontainers · respx · Playwright · Vitest

[[`Roadmap`](#roadmap-each-step-caused-the-next)] [[`Why it failed`](#why-it-failed)] [[`Screens`](#screens)] [[`DDIA design`](#design-every-rule-has-a-reason)] [[`Quick start`](#quick-start)] [[`Engineering journal`](docs/engineering-journal.md)] [[`ADRs`](docs/adr/)]

<p align="center"><img src="docs/img/project-timeline.svg" width="560" alt="How the project went, top to bottom. Build the data system: reliable data from free APIs, news sentiment with FinBERT and no peeking into the future all worked. Test the idea: beating the market with ML failed, 9.6% against SPY's 13.4% a year; the test itself was not broken; 6 more models did no better than luck; predicting risk instead worked. Ship what works: position size and risk per stock, AI explanations without made-up numbers and a web app for non-traders all worked; load tests are planned. Verdict: it did not beat the market, but it is an honest data system."></p>

## Roadmap: each step caused the next

| # | Because… | …so I… | Result |
|---|---|---|---|
| M0 | one person maintains it and the data fits on one machine | built one modular monolith and wrote every decision down as an ADR | ✅ [19 ADRs](docs/adr/), CI from day one |
| M1 | free APIs allow as few as 100 requests a day and fail often | put every provider behind a rate limiter, retries and a fallback, and made the raw log append-only | ✅ a backfill that crashed on one bad ticker [resumed from its checkpoint](docs/engineering-journal.md#6-free-data-has-edges-you-only-find-by-running-it-m4) |
| M2 | news moves prices, and a laptop has no GPU | benchmarked FinBERT on CPU before choosing a runtime | ✅ the "faster" ONNX path was [3× slower](docs/perf/finbert.md), so PyTorch stayed |
| M3 | a backtest that sees tomorrow's data looks brilliant and is worthless | stored when every fact became known, and read features only "as of" that moment | ✅ no leak possible, and an [offline rebuild](docs/perf/rebuild.md) reproduces every row |
| M4 | that made the test trustworthy | asked the real question: can ML beat a simple rule and SPY? | ❌ [9.6% vs 12.1% vs 13.4%](docs/results/backtest.md) a year |
| M4 | a bad result can also be a bug | leaked future prices on purpose to see if the test would notice | ✅ it noticed at once, so the loss was real, not a bug |
| M4 | one model proves little | tried 6 variants, with the selection rule written down *before* looking | ❌ [none beat noise](docs/results/ml-research.md), so the holdout stayed sealed |
| M4 | returns are mostly noise, but risk persists from day to day | turned the ML towards forecasting volatility | ✅ [clearly better](docs/results/volatility.md) than the naive forecast |
| M5 | a volatility forecast says how much to hold | gave every signal a position size, a bad-day loss and a stop | ✅ the database [rejects a signal without a size](docs/adr/020-forecast-risk-not-returns.md) |
| M6 | an LLM writes fluent numbers it never saw | let a free local model quote only numbers that tools returned, and checked each one | ✅ [11 of 12 answers fully grounded](docs/ml/grounding-eval.md), first words in 2.6 s |
| M7 | numbers mean nothing to someone who has never traded | wrote the app in plain words, with an "i" next to every figure | ✅ [see the screens](#screens) |
| M8 | a system is only as good as its worst seconds | will load-test the p95/p99 targets in the [NFRs](docs/nfr.md) | ⏳ planned |

## Why it failed

The backtest covers 50 large US stocks from 2015 to 2025. Each model only ever saw data from before the day it traded, and costs are included. Every number comes from [`scripts/backtest_report.py`](scripts/backtest_report.py) on a fixed snapshot ([full report](docs/results/backtest.md)).

| After costs | ML (LightGBM) | Simple rule | Holding SPY |
|---|---|---|---|
| Return a year | 9.6% | 12.1% | **13.4%** |
| Sharpe ratio | 0.65 | 0.70 | **0.80** |
| Worst fall | -35.6% | **-31.3%** | -33.7% |

1. **The signal is too weak.** The model's probabilities were honest (well calibrated) but stayed close to 50%, because daily public data says almost nothing about the next 5 days. A weak signal plus trading costs loses to doing nothing.
2. **Searching harder couldn't fix that.** More variants only raise the odds of finding luck that looks like skill. So the rule for picking a winner was fixed in advance, and it picked none.
3. **The test wasn't broken.** The same pipeline shows an information ratio above 5 the moment a future price leaks in. So the dull numbers are the honest answer, not a bug.

The real gap is probably larger: the 50 stocks were chosen among today's survivors, and that flatters both strategies ([limitations](docs/results/backtest.md#limitations)).

## Screens

The app was written for someone who has never traded. Each figure says what it shows and how to read it.

![Signals screen: each S&P 500 stock with a plain-language outlook, suggested position size and bad-day loss](docs/img/signals.png)

<details>
<summary><b>Ticker page</b>: a plain-words summary, the chart with its safety exit, and the risk figures</summary>

![Ticker page for AAPL: a plain-language summary, a 12-month candle chart with the stop price, and the signal's risk figures](docs/img/ticker.png)

</details>

<details>
<summary><b>Data quality</b>: free data is sometimes wrong, so a nightly audit lists the problems instead of hiding them</summary>

![Data quality page: counts of missing sessions, suspicious jumps and provider disagreements, with the affected stocks](docs/img/data-quality.png)

</details>

## Design: every rule has a reason

One idea drives the design: **raw data is never changed, and everything else can be rebuilt from it.** That's why a bug in a feature costs one rebuild, not a re-download that free API limits would stretch over weeks.

| Because… | …the design does this | DDIA | ADR |
|---|---|---|---|
| a fix to signal logic shouldn't require re-downloading years of data | raw tables are append-only, and `copilot rebuild` recreates all derived data offline, checked by a digest | ch. 1 | [001](docs/adr/001-system-of-record-vs-derived-data.md) |
| prices and news arrive late or get corrected, which lets backtests peek at the future | every fact stores both when it happened and when we learned it, and features read only what was known then | ch. 12 | [006](docs/adr/006-bitemporal-point-in-time.md) |
| retrying a timed-out call can repeat it | only idempotent calls are retried, with backoff and jitter. A circuit breaker and a fallback provider take over when a source dies | ch. 2, 9 | [004](docs/adr/004-network-failures.md) |
| a double click got past a disabled button in a browser test | the form creates an `Idempotency-Key` when it opens, and a `UNIQUE` constraint turns two requests into one backtest | ch. 13 | [008](docs/adr/008-idempotent-writes.md) |
| two tabs saving one watchlist would silently erase each other | each save carries a version (`ETag`/`If-Match`). On a conflict the app shows both versions and asks | ch. 8 | [013](docs/adr/013-optimistic-concurrency.md) |
| a paused "zombie" worker could wake up and overwrite newer results | jobs hold a lease with a fencing token, and the database refuses stale tokens | ch. 9 | [011](docs/adr/011-leases-and-fencing.md) |
| the UI must learn about new signals even if the worker crashes right after saving | the event is written in the same transaction as the data and streamed from there (outbox + SSE) | ch. 12 | [014](docs/adr/014-transactional-outbox.md) |
| a backtest tuned until it looks good is just noise reported as skill | the selection rule is fixed in advance, every trial is recorded, and the holdout is opened at most once | ch. 14 | [020](docs/adr/020-forecast-risk-not-returns.md) |

Every other decision (overload protection, schema evolution, data integrity and more) is in the [ADRs](docs/adr/) and the [playbook](DDIA_PLAYBOOK.md).

## Architecture

```
  React + TypeScript ──REST /v1 + SSE──▶ FastAPI modular monolith
                                           api/ → services/ → domain/ (pure, no I/O)
                                                     │
                                ports ── adapters: Tiingo · yfinance · Finnhub · SEC EDGAR · FRED · Ollama
                                                     │
                     PostgreSQL (raw: append-only · derived: rebuildable · ops: jobs, outbox)
                     Redis (rate limits, leases) · ARQ worker (ingestion, features, backtests)
```

About 520 stocks × 20 years of daily bars is roughly 2.6M rows. That fits one PostgreSQL instance easily, so the project runs on **a single node on purpose** ([ADR-002](docs/adr/002-single-node-modular-monolith.md)). The real bottleneck is API rate limits, and more servers wouldn't change that. For the same reason it has no Kafka (one producer, one consumer: an outbox is enough) and no microservices (one developer: module boundaries are enough).

Data comes from free tiers only, US market only ([why](RESEARCH.md)).

## Quick start

Requires Docker, [uv](https://docs.astral.sh/uv/) and Node 22. [Ollama](https://ollama.com) is optional and only needed for explanations.

```bash
make up && make migrate              # Postgres, Redis, API on :8000, worker
curl -s localhost:8000/health/ready
# {"status":"ok","checks":{"database":"ok","redis":"ok"}}
make web                             # http://localhost:5173
```

To load data, copy `backend/.env.example` to `backend/.env` and set `COPILOT_CONTACT_USER_AGENT`, because SEC EDGAR and Wikipedia refuse anonymous requests. Prices need no API key. News and macro data need free Finnhub and FRED keys.

```bash
cd backend
uv run copilot universe load                                    # S&P 500 members, past and present
uv run copilot ingest backfill --from 2023-01-01 --tickers AAPL,MSFT,SPY
uv run copilot features build --from 2024-01-02
uv run copilot rebuild --from 2024-01-02                        # offline rebuild: "(identical)"
```

For explanations, run `ollama pull qwen3:4b` (free, about 2.5 GB). Tests: `make lint`, `make test`, `make web-test`. CI also builds the Docker image and starts the whole stack, because tests alone once missed an image that couldn't start.

## Disclaimer

This is an educational project, and **it is not investment advice.** Its own backtest shows it would have earned less than the index.

---

Contributor and agent conventions are in [`CLAUDE.md`](CLAUDE.md).
