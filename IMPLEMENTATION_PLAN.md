# Implementation plan

Step-by-step build plan for market-signal-copilot. Each step is **one module + its tests + one commit**. The plan refines the milestone outline in `RESEARCH.md` §5 and implements the ideas in `DDIA_PLAYBOOK.md` (referenced as `[ch N]`).

**Size:** 112 steps. Steps marked **(opt)** are P2 extras: drop them if the ~100-commit budget gets tight.

---

## Rules for every step

1. **Build → test → commit.** A step's tests ship in the same commit as the code. No "add tests later" commits for new code.
2. **Green before commit:** `make lint` (ruff + mypy strict, or ESLint + tsc for web) and `make test` pass locally.
3. **Commit message** via the `git-commit-message` skill. The subject is listed per step (≤ 50 chars). Add a `DDIA: ch<N> <idea>` trailer when the step has a `[ch N]` tag.
4. **One branch per milestone** (`m1-ingestion`, …), merged through a PR once CI is green and the milestone gate passes.
5. **Milestone gate** = the checklist in `DDIA_PLAYBOOK.md` §7, plus updating the status in `CLAUDE.md` §12.
6. **Measured numbers** go to `docs/perf/` or `docs/results/`, and only then into `README.md` and `notes/cv-bullets.md`.
7. Steps that change behavior a user sees update `README.md` in the same milestone, never ahead of the code.

## Target repo layout

```
backend/
  pyproject.toml
  src/copilot/
    api/          FastAPI routers, Problem Details, dependencies
    services/     use cases (orchestrate ports, no HTTP)
    domain/       pure logic: indicators, signals, risk, backtest
    ports/        typing.Protocol interfaces (MarketData, News, Filings, Macro, LLM, Sentiment, Clock)
    adapters/     tiingo, yfinance, finnhub, marketaux, sec_edgar, fred, ollama, finbert
    infra/        settings, db, redis, rate limit, breaker, logging, metrics
    pipelines/    ingestion, features, signals, backtest jobs
    worker/       ARQ worker + schedules
    cli.py        `copilot` command
  migrations/     Alembic
  tests/          unit/ integration/ property/ chaos/ contract/ fixtures/
frontend/         Vite + React + TypeScript
docs/             adr/ nfr.md perf/ results/ ml/ runbooks/
scripts/          bench_*.py, eval_*.py, k6/
docker-compose.yml · Makefile · .github/workflows/
```

---

## M0 Foundation (13 steps) · branch `m0-foundation`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 0.01 | Initial commit: docs, skills, `.gitignore` (PDF and `notes/` excluded) | `git status` check: no PDF, no notes | `docs: add research, playbook and readme` |
| 0.02 | `backend/` package: pyproject (uv), src layout, ruff, mypy strict, pytest config | smoke test imports package | `build(backend): scaffold python package` |
| 0.03 | pre-commit hooks (ruff, mypy, end-of-file, no large files, no `*.pdf`) | hooks run clean on repo | `chore: add pre-commit hooks` |
| 0.04 | `infra/settings.py` (pydantic-settings), `.env.example` | missing/invalid env → clear error | `feat(infra): add typed settings` |
| 0.05 | structlog JSON logging + request ID middleware | request ID propagates to logs | `feat(infra): add structured logging` |
| 0.06 | FastAPI app factory, `/health/live`, `/health/ready` | httpx tests for both probes | `feat(api): add app factory and health probes` |
| 0.07 | Domain exception hierarchy → RFC 9457 Problem Details handler | each exception maps to status + body | `feat(api): map domain errors to problem details` |
| 0.08 | `Clock` port (system + fixed) and NYSE calendar wrapper (`XNYS`) [ch 9] | holidays, early close, DST boundaries | `feat(domain): add clock port and nyse calendar` |
| 0.09 | `docker-compose.yml` (Postgres, Redis), backend Dockerfile, Makefile | `make up` + `/health/ready` OK | `build: add docker compose and makefile` |
| 0.10 | Async SQLAlchemy engine, Alembic, schemas `raw`/`derived`/`ops`/`app` [ch 1] | testcontainers: upgrade + downgrade | `feat(db): add alembic and base schemas` |
| 0.11 | GitHub Actions: lint, type check, tests with service containers | CI green on PR | `ci: add lint and test workflow` |
| 0.12 | `docs/nfr.md` with SLOs (p95/p99, freshness) + ADR-003 [ch 2] | n/a | `docs(adr): define nonfunctional requirements` |
| 0.13 | ADR-001 (SoR vs derived), ADR-002 (single node + load estimate), ADR-010 (evolution) | n/a | `docs(adr): record core architecture decisions` |

## M1 Ingestion (24 steps) · branch `m1-ingestion`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 1.01 | `raw.instruments` (symbol, exchange, CIK, sector, listed/delisted dates) | constraints, upsert by CIK | `feat(db): add instruments table` |
| 1.02 | Universe loader: SEC `company_tickers.json` + S&P 500 membership history (incl. removed names) | fixture load, delisted kept | `feat(ingestion): load s&p 500 universe` |
| 1.03 | `raw.provider_payloads` + bitemporal `raw.price_bars` (`event_time`, `known_at` DB default, CHECKs, composite index) [ch 4, 12] | CHECK violations rejected, `known_at` set by DB | `feat(db): add bitemporal price bars` |
| 1.04 | `MarketDataProvider` port + typed errors (transient vs permanent) [ch 5] | error classification table test | `feat(ports): add market data port` |
| 1.05 | Shared httpx client factory with explicit per-provider timeouts [ch 9] | respx: connect/read timeout → `ProviderTimeout` | `feat(providers): add http client with timeouts` |
| 1.06 | Tiingo EOD adapter, raw payload stored with `parser_version` | VCR fixtures, truncated JSON, empty body, 404 | `feat(providers): add tiingo adapter` |
| 1.07 | yfinance adapter (sync lib in thread executor) | fixtures, rate-limit error mapping | `feat(providers): add yfinance adapter` |
| 1.08 | Redis token bucket (Lua, atomic) per provider, limits from config [ch 2] | concurrent acquire, refill with fixed clock | `feat(infra): add redis token bucket` |
| 1.09 | Retry policy: exponential backoff + full jitter, honors `Retry-After`, transient only [ch 2] | no retry on permanent, max attempts | `feat(infra): add jittered retry policy` |
| 1.10 | Circuit breaker (closed/open/half-open), state in Redis [ch 2] | state transitions, half-open probe | `feat(infra): add circuit breaker` |
| 1.11 | Fallback chain provider (Tiingo → yfinance) | **chaos:** primary 100% failing → full data | `feat(providers): add fallback chain` |
| 1.12 | pandera validation before write, rejects to `raw.quarantine` [ch 13] | bad bars quarantined with reason | `feat(ingestion): validate bars and quarantine` |
| 1.13 | Idempotent append writer (`ON CONFLICT DO NOTHING`), revisions as new rows [ch 8, 12] | rerun → no duplicates; correction → new `known_at` | `feat(ingestion): add idempotent bar writer` |
| 1.14 | `as_of(t)` point-in-time reader for prices [ch 12] | hypothesis: appending facts with `known_at > t` changes nothing | `feat(domain): add point-in-time reader` |
| 1.15 | `ops.job_runs` + checkpointed step runner [ch 5] | kill mid-job → resume, no dup, no gap | `feat(ops): add checkpointed job runner` |
| 1.16 | Redis lease + fencing token, `ops.partition_fence` check on write [ch 9] | **zombie test:** stale token write rejected | `feat(ops): add leases with fencing tokens` |
| 1.17 | ARQ worker + daily EOD schedule from NYSE calendar | schedule skips holidays, early closes | `feat(worker): schedule daily ingestion` |
| 1.18 | CLI `copilot ingest backfill --from --tickers` | integration: 3 tickers × 1 year | `feat(cli): add backfill command` |
| 1.19 | Prometheus metrics: provider outcomes, circuit state, latency histograms [ch 2] | `/metrics` exposes series | `feat(infra): add prometheus metrics` |
| 1.20 | Re-parse history from `raw.provider_payloads` after parser upgrade [ch 5] | old payload + new parser → same bars | `feat(ingestion): reparse stored payloads` |
| 1.21 | (opt) Index and query plan check, `EXPLAIN ANALYZE` saved to `docs/perf/` [ch 4] | script runs on seeded DB | `perf(db): document price query plans` |
| 1.22 | ADR-004 (network), ADR-005 (overload) | n/a | `docs(adr): record resilience decisions` |
| 1.23 | ADR-006 (bitemporal), ADR-007 (append-only), ADR-008 (idempotency) | n/a | `docs(adr): record data model decisions` |
| 1.24 | ADR-011 (fencing), ADR-012 (job runner), ADR-015 (indexes), ADR-016 (integrity) | n/a | `docs(adr): record job and storage decisions` |

## M2 News, filings, sentiment (11 steps) · branch `m2-news`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 2.01 | `raw.news_articles` (`url_hash` unique, `published_at`, `known_at`) + `raw.news_mentions` | dedup constraint, bitemporal fields | `feat(db): add news tables` |
| 2.02 | `NewsProvider` port + Finnhub adapter | fixtures, error mapping | `feat(providers): add finnhub news adapter` |
| 2.03 | Marketaux adapter as news fallback | fixtures, fallback test | `feat(providers): add marketaux fallback` |
| 2.04 | News normalization, dedup, ticker mapping | same story from 2 sources → 1 row | `feat(ingestion): dedupe and map news` |
| 2.05 | SEC EDGAR client (User-Agent, 10 req/s bucket) + 8-K events into `raw.corporate_events` | fixtures, rate limit honored | `feat(providers): add sec edgar 8-k events` |
| 2.06 | `SentimentModel` port + FinBERT (transformers) adapter | fake model in unit tests, label contract | `feat(ml): add finbert sentiment adapter` |
| 2.07 | ONNX export + onnxruntime adapter | parity: same labels as PyTorch on fixtures | `perf(ml): serve finbert via onnx` |
| 2.08 | Batch scoring job → `derived.sentiment_scores` with `model_version` [ch 1] | rerun idempotent, lineage set | `feat(pipelines): score news sentiment` |
| 2.09 | Eval script on Financial PhraseBank → `docs/ml/finbert-eval.md` | script runs, report generated | `test(ml): evaluate finbert on phrasebank` |
| 2.10 | Bench script ONNX vs PyTorch → `docs/perf/finbert.md` | script runs | `perf(ml): benchmark finbert inference` |
| 2.11 | Daily sentiment aggregate per ticker with decay, point-in-time [ch 12] | hypothesis: late news never alters past days | `feat(features): aggregate daily sentiment` |

## M3 Features and macro (9 steps) · branch `m3-features`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 3.01 | FRED/ALFRED adapter with vintages → `raw.macro_observations` [ch 12] | revision stored as new vintage | `feat(providers): add fred adapter` |
| 3.02 | Technical indicators: returns, momentum, RSI, ATR, MA cross, realized vol | known-value tests + hypothesis bounds | `feat(domain): add technical indicators` |
| 3.03 | Macro regime features (VIX level, 10Y-2Y, Fed funds change) | known-value tests | `feat(domain): add macro regime features` |
| 3.04 | Feature builder via `as_of()` → `derived.features` (`feature_set_version`, lineage) | integration on seeded DB | `feat(pipelines): build point-in-time features` |
| 3.05 | Architecture test: feature code can't import raw tables directly | import-linter rule fails on violation | `test(arch): forbid raw access in features` |
| 3.06 | Straggler handling: completeness check, `incomplete` flag, corrections as new versions [ch 12] | late source → corrected version | `feat(pipelines): handle late-arriving data` |
| 3.07 | CLI `copilot rebuild --from` (drop + rebuild `derived`, no network) [ch 1] | hash before == hash after; network disabled | `feat(cli): add derived data rebuild` |
| 3.08 | Parquet snapshot export with content-hash `snapshot_id` [ch 4, 11] | same input → same snapshot id | `feat(data): export feature snapshots` |
| 3.09 | (opt) Feature catalog `docs/features.md` | n/a | `docs: add feature catalog` |

## M4 Signals and backtest (15 steps) · branch `m4-backtest`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 4.01 | Forward-return labels with horizon, no leakage | label at T uses only T+1..T+h prices | `feat(domain): add forward return labels` |
| 4.02 | Rule-based baseline signal (momentum + sentiment) | deterministic output on fixtures | `feat(signals): add rule-based baseline` |
| 4.03 | Walk-forward splitter (expanding window + embargo) | no train/test overlap, embargo gap | `feat(ml): add walk-forward splitter` |
| 4.04 | LightGBM model on snapshot, fixed seed | learns synthetic signal, reproducible | `feat(ml): add lightgbm signal model` |
| 4.05 | Probability calibration (isotonic) + reliability metrics | calibrated probs in [0,1], monotonic | `feat(ml): calibrate signal probabilities` |
| 4.06 | Vectorized backtester core (positions → returns) | matches hand-computed example | `feat(backtest): add vectorized engine` |
| 4.07 | Transaction cost + slippage model | costs reduce returns as expected | `feat(backtest): model costs and slippage` |
| 4.08 | Metrics: CAGR, Sharpe, Sortino, max DD, hit rate, turnover | known series → known values | `feat(backtest): add performance metrics` |
| 4.09 | SPY buy-and-hold benchmark in every report | benchmark always present | `feat(backtest): compare against spy` |
| 4.10 | Backtest as pure function, `cache_key` → `derived.backtest_runs` [ch 11] | 2 runs → bit-identical metrics | `feat(backtest): make runs deterministic` |
| 4.11 | Leakage control test: injected leak inflates results, real pipeline doesn't [ch 12] | test passes | `test(backtest): add leakage control test` |
| 4.12 | Daily signal job → `derived.signals` | integration, lineage present | `feat(pipelines): generate daily signals` |
| 4.13 | `derived.signal_dashboard` materialized view, concurrent refresh [ch 3, 4] | view == rebuild from base tables | `feat(db): add signal dashboard view` |
| 4.14 | Backtest report → `docs/results/backtest.md` (honest, with costs) | script runs | `docs(results): add backtest report` |
| 4.15 | ADR-009 (deterministic batch) | n/a | `docs(adr): record batch reproducibility` |

## M5 Risk and sizing (6 steps) · branch `m5-risk`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 5.01 | Historical VaR / CVaR | hypothesis: VaR monotonic in confidence | `feat(risk): add var and cvar` |
| 5.02 | Volatility-targeting position size from the `lgbm-vol@1` forecast, EWMA fallback when missing (ADR-020) | size shrinks as forecast vol rises; fallback used when the forecast is absent | `feat(risk): add volatility targeting` |
| 5.03 | Fractional Kelly from calibrated probability, hard cap (the return edge is unproven, see `docs/results/ml-research.md`, so the fraction and cap stay conservative) | hypothesis: size ≤ cap, never negative | `feat(risk): add capped kelly sizing` |
| 5.04 | ATR-based stop + expected drawdown | known-value tests | `feat(risk): add atr stops` |
| 5.05 | Portfolio constraints: sector exposure cap, weights ≤ 1 | hypothesis: constraints always hold | `feat(risk): enforce portfolio constraints` |
| 5.06 | Attach size and risk to every signal | integration: no signal without risk | `feat(pipelines): attach risk to signals` |

## M6 API and AI explain (15 steps) · branch `m6-api-llm`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 6.01 | `GET /v1/tickers/{symbol}` + bars with `data_as_of`, `staleness` [ch 13] | staleness computed from calendar | `feat(api): add ticker and bars endpoints` |
| 6.02 | `GET /v1/signals` from the materialized view, cursor pagination | p95 budget test on seeded DB | `feat(api): add signals endpoint` |
| 6.03 | `POST /v1/backtests` with `Idempotency-Key` [ch 13] | 2 concurrent same key → 1 run; other payload → 422 | `feat(api): add idempotent backtest creation` |
| 6.04 | `GET /v1/backtests/{id}`, compare two runs | 404 as Problem Details | `feat(api): add backtest results endpoints` |
| 6.05 | Watchlists CRUD with `ETag` / `If-Match` [ch 8] | stale ETag → 412 | `feat(api): add watchlists with etags` |
| 6.06 | `LLMProvider` port, Ollama adapter (timeouts, typed errors), fake LLM | adapter fixtures, fake used in tests | `feat(llm): add llm port and ollama adapter` |
| 6.07 | Tools: `get_signal`, `get_backtest`, `get_news`, `get_risk` | each tool returns typed data | `feat(llm): add analysis tools` |
| 6.08 | Structured output (thesis, risks, invalidation) + validation | invalid output rejected | `feat(llm): add structured explanations` |
| 6.09 | Grounding check: every number in the answer comes from a tool [ch 14] | ungrounded number → flagged | `feat(llm): add grounding check` |
| 6.10 | `POST /v1/explain` streamed over SSE | stream order, error event | `feat(api): stream explanations over sse` |
| 6.11 | Load shedding: concurrency cap → 503 + `Retry-After` [ch 2] | cap + 1 request → 503 | `feat(api): shed load on explain` |
| 6.12 | (opt) Outbox + relay → `/v1/events` SSE [ch 12] | crash after commit → event still sent | `feat(ops): add outbox event relay` |
| 6.13 | Nightly reconcile job + `GET /v1/admin/data-quality` [ch 13] | injected divergence → reported | `feat(ops): add data quality audit` |
| 6.14 | Grounding eval set → `docs/ml/grounding-eval.md` | script runs with fake + real flag | `test(llm): evaluate grounding rate` |
| 6.15 | ADR-014 (outbox), ADR-018 (LLM grounding and ethics) | n/a | `docs(adr): record llm and event decisions` |

## M7 Frontend (13 steps) · branch `m7-web`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 7.01 | Vite + React + TS strict, ESLint, Vitest | smoke render test | `build(web): scaffold react app` |
| 7.02 | Generated API types (`openapi-typescript`) + `oasdiff` breaking-change check in CI [ch 5] | CI fails on breaking change | `ci: add api contract check` |
| 7.03 | App shell, routing, TanStack Query, error boundary, Problem Details display | error states render | `feat(web): add app shell and data layer` |
| 7.04 | Signals dashboard (sort, filter, staleness badge) | Testing Library: badge on stale data | `feat(web): add signals dashboard` |
| 7.05 | Ticker page: candles (lightweight-charts), signal markers, news | renders with fixture data | `feat(web): add ticker page` |
| 7.06 | Risk and sizing panel per signal | values match API fixture | `feat(web): add risk panel` |
| 7.07 | Backtest form (`Idempotency-Key` created on open), results, compare | double submit → one request key | `feat(web): add backtest screens` |
| 7.08 | Watchlist editor with ETag conflict dialog | 412 → conflict dialog | `feat(web): handle watchlist conflicts` |
| 7.09 | AI explain panel (SSE stream, 503 message) | stream renders incrementally | `feat(web): add explanation panel` |
| 7.10 | (opt) Live refresh: `/v1/events` → `invalidateQueries` | event triggers refetch | `feat(web): refresh on server events` |
| 7.11 | Data quality screen | renders audit results | `feat(web): add data quality screen` |
| 7.12 | Playwright E2E: double-click backtest, explain flow, ETag conflict | 3 E2E specs green in CI | `test(web): add end-to-end flows` |
| 7.13 | ADR-013 (optimistic concurrency) | n/a | `docs(adr): record concurrency decision` |

## M8 Wrap-up (6 steps) · branch `m8-release`

| ID | Build | Tests | Commit subject |
|---|---|---|---|
| 8.01 | k6 load test → `docs/perf/load-test.md` (p50/p95/p99 vs SLOs) [ch 2] | script runs against compose stack | `test(perf): add load test and results` |
| 8.02 | Coverage gate in CI (≥85% `domain/` + `services/`) + CI/coverage badges | CI enforces gate | `ci: enforce coverage gate` |
| 8.03 | (opt) Grafana dashboard provisioning | dashboard loads | `feat(ops): add grafana dashboard` |
| 8.04 | C4 diagrams (exported SVG) + ADR-017 (testing strategy) | n/a | `docs: add architecture diagrams` |
| 8.05 | README final pass with the `readme` skill: install, usage, measured results, DDIA table → ADR links, limitations and ethics | every README command run once | `docs: finalize readme with results` |
| 8.06 | `CHANGELOG.md`, tag `v1.0.0` | n/a | `chore(release): prepare v1.0.0` |

After M8, fill the `[__]` placeholders in `notes/cv-bullets.md` from `docs/perf/` and `docs/results/`. Not committed: `notes/` is private.

---

## Summary

| Milestone | Steps | Of which (opt) |
|---|---|---|
| M0 Foundation | 13 | 0 |
| M1 Ingestion | 24 | 1 |
| M2 News, filings, sentiment | 11 | 0 |
| M3 Features and macro | 9 | 1 |
| M4 Signals and backtest | 15 | 0 |
| M5 Risk and sizing | 6 | 0 |
| M6 API and AI explain | 15 | 1 |
| M7 Frontend | 13 | 1 |
| M8 Wrap-up | 6 | 1 |
| **Total** | **112** | **5** |

Without the optional steps the plan is 107 commits. Fix-up commits from review are expected on top of this and don't count against the plan.
