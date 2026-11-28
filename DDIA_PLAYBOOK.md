# DDIA Playbook: market-signal-copilot

> **Audience:** instructions for me (Claude) while building this project. Read it before every milestone (M0–M8 in `RESEARCH.md`) and before every architectural decision.
>
> **Reference model:** *Designing Data-Intensive Applications*, 2nd ed. (Kleppmann & Riccomini, O'Reilly 2026), **DDIA** below. Page numbers refer to the print edition (table of contents).
>
> **Goal:** show a recruiter hiring a **mid/senior full-stack Python engineer** that specific DDIA ideas were applied *deliberately*, with justification and trade-offs. The point isn't to use everything. It's to use the right things and to be able to say what we are *not* doing and why.

---

## 0. Working rules (always apply)

1. **Every non-trivial decision gets an ADR** in `docs/adr/NNN-title.md`, using the template in section 4 (skill: `adr-writer`). Every ADR has a **"DDIA reference"** field (chapter + page) and an **"Alternatives considered / why not"** section.
2. **Every idea needs evidence in code**: a test, a metric or a script. An idea without evidence is just a claim. The "Evidence" part of each idea in section 2 is mandatory.
3. **The README stays current:** an "Architecture: inspired by DDIA" section with an *idea → where in the code → ADR* table. A recruiter must find it within 30 seconds.
4. **Never quote the book verbatim** beyond single terms (e.g. "fencing token", "human fault tolerance"). Paraphrase and cite the page. Copyright.
5. **The book's PDF never goes into the repo.** `*.pdf` is in `.gitignore`. Check `git status` before every `git add`.
6. **Simplicity over showing off** (DDIA ch. 2, "Simplicity", p. 54). If an idea needs a new infrastructure component (Kafka, Temporal, sharding), **reject it by default** and write an ADR stating the scale at which it would be introduced. Showing restraint is a senior signal.
7. **Full-stack:** every backend idea with a UI consequence (idempotency key, optimistic concurrency, data freshness, streaming) must be implemented **end to end, all the way into React**. That's what separates full-stack from "a backend with a frontend glued on".
8. Small commits, Conventional Commits (skill: `git-commit-message`). A commit that implements an idea carries a trailer, e.g. `DDIA: ch9 fencing tokens`.

---

## 1. Architectural thesis (one-liner for the README and interviews)

> *Raw market data is an immutable, bitemporal **system of record**. Features, signals and backtests are **derived data** that can be rebuilt deterministically at any time. Everything that touches the network (external APIs, the LLM) is treated as unreliable: timeouts, idempotency, backoff, circuit breakers.*

About 80% of the decisions below follow from this one thesis.

---

## 2. Selected ideas: what, why, how, evidence

Priorities: **P1** = core, must have. **P2** = strong addition, do it if the plan allows. **P3** = ADR only, "deliberately not doing".

### Quick map

| # | DDIA idea | Ch. / p. | Priority | Milestone | ADR |
|---|---|---|---|---|---|
| 1 | Systems of record vs derived data | 1 / 10; 13 / 540 | P1 | M0–M1 | 001 |
| 2 | Single-node instead of distributed (deliberate) + load estimation | 1 / 19–21; 2 / 50 | P1 | M0 | 002 |
| 3 | Nonfunctional requirements: percentiles, SLOs, tail latency amplification | 2 / 37–42 | P1 | M0, M8 | 003 |
| 4 | A network call is not a function call: timeouts, partial failures | 5 / 182–183; 9 / 347–355 | P1 | M1 | 004 |
| 5 | Overload: retry storms, backoff + jitter, circuit breaker, token bucket, load shedding | 2 / 37–38 | P1 | M1 | 005 |
| 6 | **Event time vs processing time → bitemporal model, point-in-time** | 12 / 518–523 | **P1 (star)** | M1, M3 | 006 |
| 6b | Knowledge cutoff, macro vintages, versioned feature corrections (extends idea 6) | 12 / 518–523 | P1 | M3 | 019 |
| 7 | Immutable log + materialized views ("light" event sourcing/CQRS) | 3 / 101; 4 / 143; 12 / 508 | P1 | M1, M4 | 007 |
| 8 | Idempotency and the end-to-end argument (request ID from the client) | 13 / 562–566; 8 / 334 | P1 | M1, M7 | 008 |
| 9 | Batch: immutable inputs, deterministic outputs, *human fault tolerance* | 11 / 451–452 | P1 | M4 | 009 |
| 10 | Encoding & evolution: "data outlives code", backward/forward compatibility | 5 / 161–178 | P1 | M0, M1, M7 | 010 |
| 11 | Leases + **fencing tokens** for jobs | 9 / 373–376 | P2 | M1 | 011 |
| 12 | "Light" durable execution: job state in Postgres instead of Temporal | 5 / 187–189 | P2 | M1 | 012 |
| 13 | Lost updates → optimistic concurrency (compare-and-set, ETag) | 8 / 299–303 | P2 | M7 | 013 |
| 14 | Outbox instead of dual writes → SSE notifications | 12 / 500–506; 5 / 189 | P2 | M6–M7 | 014 |
| 15 | Indexes and analytical storage (composite index, columnar Parquet/DuckDB) | 4 / 132, 136–143 | P2 | M1, M4 | 015 |
| 16 | Timeliness vs integrity + "trust, but verify" (data audit) | 13 / 571–579 | P1 | M1, M7 | 016 |
| 17 | Unreliable clocks: UTC, monotonic clock, exchange calendar | 9 / 358–366 | P1 | M1 | (in 006) |
| 18 | Randomized / property-based testing + fault injection | 9 / 384 | P1 | whole project | 017 |
| 19 | Doing the right thing: predictions, accountability, feedback loops | 14 / 586–588 | P1 | M8 | 018 |
| 19b | Forecast risk, not returns: honest model selection, holdout once (extends idea 19) | 14 / 586–588; 13 / 571–579 | P1 | M4 | 020 |
| 20 | Replication, sharding, consensus, Kafka | 6, 7, 10, 12 | **P3** | — | 002 |

---

### Idea 1: Systems of record vs derived data (ch. 1, p. 10; ch. 13, p. 540)

**From the book:** a system of record holds the canonical version of a fact, written once. Derived data is the output of transforming other data and can be recreated if lost or wrong.

**Problem in the project:** prices, news and macro data come from external APIs with tight rate limits. Features, signals and backtests change with every algorithm fix.

**Decision:**
- `raw` schema (system of record): `raw.price_bars`, `raw.news_articles`, `raw.macro_observations`, `raw.provider_payloads`. **INSERT only, never UPDATE/DELETE**. Corrections are new rows (see idea 7).
- `derived` schema: `derived.features`, `derived.sentiment_scores`, `derived.signals`, `derived.backtest_runs`. Every row carries **lineage**: `pipeline_version`, `input_snapshot_id`, `computed_at`.
- `make rebuild-derived` (CLI `copilot rebuild --from 2015-01-01`) drops and rebuilds all of `derived` from `raw` **without a single network call**.

**Evidence:** integration test: (1) seed `raw` from fixtures, (2) compute `derived`, (3) dump a hash, (4) `rebuild`, (5) the hash is identical. CV metric: full rebuild time for N tickers × M years.

**Interview line:** "Changing the signal algorithm doesn't require re-downloading data. Raw is the source of truth, everything else is a cache I can throw away."

---

### Idea 2: Single-node on purpose + load estimation (ch. 1, p. 19–21; ch. 2, p. 50)

**From the book:** distributed systems carry real costs (partial failures, operational complexity). If the problem fits on one machine, single-node is often better. Microservices mainly solve an organizational problem (many teams), not a performance one.

**Decision:** a **modular monolith** (FastAPI) + one worker process + PostgreSQL + Redis. No microservices, Kafka, sharding or replication.

**Mandatory back-of-the-envelope estimate in ADR-002** (describe load with parameters, as in ch. 2):
- ~520 US tickers (S&P 500 + SPY + 11 sector ETFs) × 252 sessions × 20 years ≈ **2.6M rows** of daily bars → about 0.5 GB with indexes. Fits in a laptop's RAM.
- News: ~520 tickers × ~5/day → ~1M rows/year.
- API traffic: a portfolio project, <10 RPS. The bottleneck is **external API rate limits**, not our database.
- **When I'd change my mind:** intraday tick data (billions of rows) → time partitioning or TimescaleDB, then a columnar store. Many independent event consumers → a log-based broker (ch. 12, p. 495).

**Evidence:** the ADR + `EXPLAIN ANALYZE` of the key queries on the full dataset in `docs/perf/`.

---

### Idea 3: Nonfunctional requirements, percentiles, tail latency (ch. 2, p. 37–42)

**From the book:** averages hide slow requests, so measure p50/p95/p99. When one user request needs several backend calls, the chance of hitting a slow one grows (*tail latency amplification*). SLOs are defined in percentiles.

**Decision:**
- `docs/nfr.md` from the start (M0), with concrete numbers. Example: `GET /v1/signals` p95 < 150 ms, p99 < 400 ms. `POST /v1/explain`: time-to-first-token p95 < 2 s. EOD freshness: < 2 h after market close (90% of days).
- **Rule: no external data API call on a user request path.** Signals are precomputed by the worker and the API reads only from our database. This avoids tail latency amplification by design. The one exception is the LLM in `/explain`, which is why it streams (SSE) and has its own SLO.
- Prometheus **histograms** (not averages) per endpoint and per provider. Grafana dashboard as a bonus.

**Evidence:** k6/locust load test with p50/p95/p99 in the README. These numbers go into the CV.

---

### Idea 4: A network call is not a function call (ch. 5, p. 182–183; ch. 9, p. 347–355)

**From the book:** RPC pretends a remote call is local (*location transparency*), which is fundamentally flawed. A network request can be lost, arrive late, or have an **unknown outcome** (a timeout doesn't tell you whether the operation ran). Timeouts can't be tuned perfectly because delays are unbounded.

**Decision:**
- The `MarketDataProvider` port returns domain types or raises **typed** exceptions: `ProviderTimeout`, `ProviderRateLimited(retry_after)`, `ProviderUnavailable`, `ProviderDataInvalid`, `ProviderNotFound`. They split into **transient** (retrying makes sense) and **permanent** (don't retry).
- Every `httpx` client has an **explicit timeout** (connect/read/total), configured per provider. Never the default.
- Retry only **idempotent** operations (GETs) and only on transient errors.

**Evidence:** `respx` tests simulating timeouts, 429 with `Retry-After`, 500s, truncated JSON and empty responses, each with defined behavior.

---

### Idea 5: Overload: retry storms, backoff, circuit breaker, token bucket (ch. 2, p. 37–38)

**From the book:** an overloaded service plus clients that keep retrying = a **retry storm**, which can lock in the failure (*metastable failure*). Remedies: randomized exponential backoff, a client-side circuit breaker or token bucket, server-side load shedding and backpressure.

**Decision (all four, because we have a real reason: hard free-tier limits):**
- **Token bucket** in Redis per provider (atomic, Lua script). Limits live in config (e.g. Tiingo 50/h, 1000/day).
- **Exponential backoff + full jitter** (`tenacity`), honoring `Retry-After`.
- **Circuit breaker** per provider (closed → open → half-open), state in Redis. An open breaker means an immediate **fallback** to the next provider in the chain.
- **Load shedding** on our API: cap concurrent `/explain` calls (the LLM is expensive). Over the cap → 503 + `Retry-After`, and the frontend shows a meaningful message rather than "something went wrong".

**Evidence:** chaos test: the primary provider returns 100% errors → the breaker opens after N failures → fallback → complete data. Metrics: `provider_requests_total{provider,outcome}`, `circuit_state`. CV number: "0 lost days of data during a simulated provider outage".

---

### Idea 6 ⭐: Event time vs processing time → bitemporality and point-in-time (ch. 12, p. 518–523)

**From the book:** the time an event happened is not the time the system processed it. Mixing them up produces bad data, especially with delays and reprocessing.

**Why this is the most important idea in the project:** in finance this is exactly **look-ahead bias**. If a backtest for day T uses a news item published on T but fetched on T+2, or a price later adjusted for a split or dividend, the result is a lie. The book provides the vocabulary and the model, and I apply it to the domain. **This is the headline interview story.**

**Decision: a bitemporal model:**
- Every fact in `raw` has two time axes:
  - `event_time` (`bar_date`, `published_at`, `observation_date`): when the fact applies in the real world,
  - `known_at` (= `ingested_at`; for FRED, `realtime_start` from ALFRED where available): since when the system knew it.
- All feature-building queries go through **one function**, `as_of(t)`, which filters `event_time <= t AND known_at <= t` and takes the latest known version. Direct SELECTs from `raw` in feature code are forbidden (lint / architecture test).
- Data revisions (price corrections, macro revisions) are **new rows** with a new `known_at`, never UPDATEs.
- *Straggler events* (p. 519): the daily feature pipeline for day T runs only once all required sources report completeness for T. Otherwise it computes with an `incomplete` flag. A late news item or price correction produces a **correction** (a new version of the features with a new `known_at`), never a silent rewrite of history. This is one of the book's strategies: publish a corrected value.

**Evidence (must be property-based, `hypothesis`):** for random data and a random T, `features(T)` **does not change** when any facts with `known_at > T` are appended. That's a formal no-look-ahead test. Second test: a backtest with a deliberately injected leak produces "too good" results, and our pipeline doesn't.

**Interview line:** "I applied DDIA's event time vs processing time distinction as a bitemporal data model. Every feature is computed point-in-time, and a property-based test rules out look-ahead bias."

---

### Idea 7: Immutable log + materialized views (ch. 3, p. 101; ch. 4, p. 143; ch. 12, p. 508)

**From the book:** write data as an immutable event log and derive read-optimized representations from it (CQRS). Materialized views are precomputed query results.

**Decision ("light" version, no event sourcing framework):**
- The `raw.*` tables are append-only (idea 1) and act as the log.
- UI read models: `derived.signal_dashboard` (a Postgres `MATERIALIZED VIEW`, or a table the worker refreshes after each run), `derived.latest_bars`.
- `REFRESH MATERIALIZED VIEW CONCURRENTLY` so reads aren't blocked.

**Trade-off (in the ADR):** full event sourcing with projections is overkill for a single write model. We take only the benefits: auditability, rebuilds and fast reads.

**Evidence:** a test that rebuilding the view from the log equals incremental maintenance. p95 of `/signals` with and without the view (number for the README).

---

### Idea 8: Idempotency and the end-to-end argument (ch. 13, p. 562–566; ch. 8, p. 334)

**From the book:** a database transaction isn't enough when a request passes through several network hops. The client generates a **unique request ID** (e.g. a UUID in the form) that travels all the way to the database and is protected by a `UNIQUE` constraint, so duplicates are suppressed end to end.

**Decision (full-stack, end to end):**
- **Ingestion:** upserts on the natural key `(instrument_id, event_time, source, known_at)` + `ON CONFLICT DO NOTHING`. A repeated job creates no duplicates.
- **API:** `POST /v1/backtests` and other mutations require an **`Idempotency-Key`** header. Table `api_idempotency(key UNIQUE, request_hash, response, created_at)`. Same key + same payload returns the stored response. Same key + different payload returns `422`.
- **React:** the key is generated (`crypto.randomUUID()`) **when the form opens**, not on click. A double click, a TanStack Query retry or a page refresh won't start two backtests.

**Evidence:** API test (two concurrent POSTs with the same key create one backtest) + E2E test (Playwright: double click).

---

### Idea 9: Batch: immutable inputs, deterministic outputs (ch. 11, p. 451–452)

**From the book:** a batch job reads immutable input and builds its output from scratch. If the output is wrong, fix the code and rerun. That's *human fault tolerance*: a buggy deploy doesn't destroy data irreversibly.

**Decision:**
- A backtest is a pure function `(input_snapshot_id, config, code_version, seed) → result`. The cache key is a hash of those four. Same key means the same result, with no recomputation.
- `input_snapshot_id` points to a frozen feature snapshot (Parquet, idea 15). A backtest never reads the live database.
- Results are versioned, never overwritten. The UI can compare run A vs run B.

**Evidence:** determinism test (two runs of the same config produce bit-identical metrics) and a "rollback" test: a bad code version → results flagged → rebuild with the previous version.

---

### Idea 10: Encoding & evolution, "data outlives code" (ch. 5, p. 161–178)

**From the book:** data lives longer than the code that wrote it. Schema changes must stay backward compatible (new code reads old data) and forward compatible (old code tolerates new data), because both versions run at once during a deploy.

**Decision:**
- **Raw provider payloads** are stored in `raw.provider_payloads` (JSONB + `parser_version`). After a provider format change or a parser bug, **re-parse history without re-fetching**.
- **API:** `/v1` prefix, additive changes only (new optional fields). Removing a field or changing its type requires `/v2`. Pydantic uses `extra="ignore"` on provider input.
- **Alembic migrations in expand → migrate → contract mode** (add the column, backfill, then drop the old one). Documented in `docs/runbooks/migrations.md`.
- **Frontend–backend contract:** TS types generated from OpenAPI (`openapi-typescript`). CI diffs the schema against the previous release (`oasdiff`) and **fails on a breaking change** without a version bump.

**Evidence:** a CI "contract check" job + a test that the new parser reads old payloads from fixtures.

---

### Idea 11: Leases and fencing tokens (ch. 9, p. 373–376) [P2]

**From the book:** a process may believe it still holds a lock or lease after it expired (GC pause, network delay). That's a *zombie*. The fix: every lease grant returns an **increasing fencing token**, and the storage rejects writes carrying an older token.

**Problem in the project:** the scheduler plus two worker replicas (or a restart mid-run) can run the same ingestion or recomputation job for the same day concurrently.

**Decision:**
- Lease in Redis (`SET NX PX`) **plus** a fencing token = a Postgres sequence (`job_runs.id` or a dedicated `SEQUENCE`).
- Writes to `derived.*` for a given partition (e.g. `(pipeline, as_of_date)`) go through `UPDATE ... WHERE last_fencing_token < :token`. A zombie with a lower token is rejected and logs `fenced_off`.
- Be honest in the ADR: a Redis lock alone (Redlock) is **not enough** for correctness. The data store has to enforce fencing. That is exactly the book's argument.

**Evidence:** a test where worker A stalls (an artificial `sleep` > TTL), worker B takes over the lease, A "wakes up" and tries to write, and A's write is rejected.

---

### Idea 12: "Light" durable execution (ch. 5, p. 187–189) [P2]

**From the book:** workflow engines (Temporal, Restate) log steps and their results, so after a failure they resume without repeating side effects. External APIs still have to be idempotent.

**Decision:** **no** Temporal (a new component and overkill, see rule 6). Instead:
- Table `job_runs(id, pipeline, partition_key, status, attempt, checkpoint JSONB, fencing_token, started_at, finished_at, error)`.
- Pipelines are split into **small idempotent steps** (fetch → validate → store → derive), with a checkpoint after each. A restart resumes from the last successful step.
- Executor: ARQ (Redis). Postgres is the source of truth for job state.
- ADR-012 states when I'd move to Temporal/Dagster: >20 pipelines, DAG dependencies, or the need for a backfill UI.

**Evidence:** a "kill -9 halfway" test: the job resumes, with no duplicates and no missing days.

---

### Idea 13: Lost updates and optimistic concurrency (ch. 8, p. 299–303) [P2]

**From the book:** two concurrent read-modify-write cycles lose one of the changes. Fixes: atomic operations, explicit locks or **compare-and-set**.

**Decision (full-stack):** watchlists and user risk settings have a `version` column. The API returns an `ETag`, and `PUT/PATCH` requires `If-Match`. A conflict returns `412 Precondition Failed`. React shows "this was changed in another tab: reload or overwrite".

**Evidence:** API test (two PATCHes with the same ETag: one 200, one 412) + a component test for the conflict UI.

---

### Idea 14: Outbox instead of dual writes (ch. 12, p. 500–506) [P2]

**From the book:** writing to the database and sending a message elsewhere in parallel (a dual write) leads to inconsistency when a failure lands between the two. Better to record the event in the same transaction (an outbox) and send it asynchronously.

**Decision:** after recomputing signals, the worker writes `derived.signals` and an `outbox(event_type='signals_updated', payload)` row in **the same transaction**. A relay (a loop in the API, or `LISTEN/NOTIFY`) publishes the event to the SSE stream `/v1/events`. React (TanStack Query) calls `invalidateQueries`, and the dashboard refreshes itself.

**Evidence:** a "crash after commit, before publish" test: after restart the relay delivers the event (at-least-once), and the frontend handles duplicates idempotently.

---

### Idea 15: Indexes and analytical storage (ch. 4, p. 132, 136–143) [P2]

**From the book:** multi-column and covering indexes. OLTP and analytics have different access patterns. Columnar storage and vectorized execution speed up analytical scans.

**Decision:**
- Postgres (OLTP + serving): composite index `(instrument_id, event_time DESC) INCLUDE (close, volume)` for "last N bars" queries.
- Analytics and backtests: export a feature snapshot to **Parquet** (columnar, immutable, idea 9), read with **DuckDB / pandas (pyarrow)**. This separates the operational and analytical paths (ch. 1, p. 3).
- No TimescaleDB to start (estimate in idea 2). The ADR's entry condition: intraday data.

**Evidence:** `docs/perf/`: `EXPLAIN ANALYZE` before and after the index, and backtest time on Postgres vs Parquet + DuckDB. Both numbers are CV material.

---

### Idea 16: Timeliness vs integrity + "trust, but verify" (ch. 13, p. 571–579)

**From the book:** "consistency" bundles two different requirements. **Timeliness** may be violated temporarily. **Integrity** (no contradictions, no data loss) must always hold. Rather than blindly trusting assumptions, **audit** the data periodically.

**Decision:**
- **Integrity, enforced hard:** database constraints (`CHECK high >= low`, `CHECK volume >= 0`, `UNIQUE`, FKs) and `pandera` schemas before writing to `raw`. Rejected records go to `raw.quarantine` with a reason instead of disappearing.
- **Timeliness, soft and explicit:** every API response includes `data_as_of` and `staleness`. The UI shows a "yesterday's data" or "delayed" badge instead of pretending to be fresh.
- **Audit (verify):** a nightly `reconcile` job compares primary vs fallback prices for a sample of tickers (alert on > 0.5% divergence), detects missing sessions (against the exchange calendar), unhandled splits and duplicates. Results are exposed at `GET /v1/admin/data-quality` and on a UI screen.

**Evidence:** a data quality report and the `data_quality_issues_total` metric. For the CV: "an automated quality audit caught X anomalies in free provider data".

---

### Idea 17: Unreliable clocks (ch. 9, p. 358–366)

**From the book:** time-of-day clocks can jump (NTP), so durations are measured with a **monotonic clock**. Timestamps from different machines can't be relied on for ordering.

**Decision:**
- The database stores only `timestamptz` in UTC. The market time zone (America/New_York) exists only in the calendar and presentation layers. DST transitions are a classic source of off-by-one-hour bugs, so they get explicit tests.
- Timeouts, backoff, circuit breakers and latency metrics use `time.monotonic()` / `perf_counter()`, never `datetime.now()`.
- The "trading day" comes from the NYSE calendar (`exchange_calendars`, `XNYS`), not the system date. It covers holidays, early closes (e.g. the day after Thanksgiving) and unscheduled closures.
- `known_at` is assigned by the **database** (`DEFAULT now()` inside the transaction), not by the worker, so the bitemporal axis has a single time source.
- An injected `Clock` port for tests. Tests never depend on the real date.

---

### Idea 18: Randomized testing and fault injection (ch. 9, p. 384)

**From the book:** in systems with partial failures, example-based tests aren't enough. Randomized and property-based testing and fault simulation help, and formal methods in the extreme.

**Decision:**
- `hypothesis` for: no look-ahead (idea 6), risk metric invariants (VaR monotonic in the confidence level, position size ≤ cap, weights sum ≤ 1), encoding round-trips.
- Fault injection at the adapter level (`respx`: random timeouts, 429s and 5xx with a seed) + the chaos tests from ideas 5 and 11–12.
- `testcontainers`: tests run against **real** Postgres and Redis. No database mocks.

---

### Idea 19: Doing the right thing (ch. 14, p. 586–588)

**From the book:** predictive systems affect people's decisions. Accountability, explainability, and watching out for self-reinforcing feedback loops.

**Decision:**
- Every signal has an **explanation**: feature contributions + news sources + an LLM rationale grounded only in tool outputs, with a grounding check.
- Honest metrics: backtests **always** include costs and sit next to a benchmark. Uncertainty (intervals, calibration) is shown in the UI.
- A "not investment advice" disclaimer in the UI and README. Personal data minimized to what an account needs.
- A README "Limitations & ethics" section: survivorship bias in free data, overfitting risk, feedback loop risk if many people acted on the same signals.

---

### Idea 20 (P3): what we deliberately do NOT do

| DDIA topic | Why not (ADR-002) | When I'd introduce it |
|---|---|---|
| Replication (ch. 6) | one user, data rebuildable from `raw` + `pg_dump` backups | HA / RPO≈0 requirements, read-heavy traffic |
| Sharding (ch. 7) | ~2.6M rows fit in RAM | tick data, hundreds of millions of rows per day |
| Consensus / linearizability (ch. 10) | a single Postgres gives us this "for free" | multiple independent stores needing coordination |
| Kafka / log-based broker (ch. 12) | one producer, one consumer. Outbox + Redis are enough | many consumers, stream replay, CDC into other systems |
| Microservices (ch. 1, p. 21) | one team (me). Module boundaries are enough | multiple teams with independent deploy cycles |
| Temporal (ch. 5, p. 187) | idea 12 covers the need | see idea 12 |

> This table goes into the README. A senior reviewer will see that I know the tools **and** when not to use them.

---

## 3. Data model sketch (from ideas 1, 6, 7, 8, 11, 12)

```sql
-- SYSTEM OF RECORD (append-only)
raw.instruments        (id, symbol, exchange /*NYSE|NASDAQ|...*/, cik /*SEC id*/, sector,
                        listed_from, delisted_at, ...)  -- delisted kept: survivorship bias
raw.provider_payloads  (id, source, endpoint, request_params, payload JSONB,
                        parser_version, known_at DEFAULT now())
raw.price_bars         (instrument_id, bar_date /*event_time*/, open, high, low, close,
                        adj_close, volume, source, payload_id, known_at DEFAULT now(),
                        UNIQUE (instrument_id, bar_date, source, known_at),
                        CHECK (high >= low AND volume >= 0))
raw.news_articles      (id, url_hash UNIQUE, published_at /*event_time*/, title, body,
                        source, known_at DEFAULT now())
raw.news_mentions      (article_id, instrument_id)
raw.macro_observations (series_id, observation_date, value, vintage_date, known_at)
raw.quarantine         (source, payload_id, reason, known_at)

-- DERIVED (rebuildable, with lineage)
derived.sentiment_scores (article_id, model, model_version, label, score, computed_at)
derived.features         (instrument_id, as_of_date, feature_set_version, values JSONB,
                          input_snapshot_id, computed_at)
derived.signals          (instrument_id, as_of_date, model_version, direction, prob,
                          size_pct, stop, var_95, explanation_ref, computed_at)
derived.backtest_runs    (id, cache_key UNIQUE, snapshot_id, config JSONB,
                          code_version, seed, metrics JSONB, created_at)

-- OPERATIONAL
ops.job_runs         (id, pipeline, partition_key, status, attempt, checkpoint JSONB,
                      fencing_token, started_at, finished_at, error)
ops.partition_fence  (pipeline, partition_key, last_fencing_token, PRIMARY KEY (...))
ops.outbox           (id, event_type, payload JSONB, created_at, published_at)
app.api_idempotency  (key UNIQUE, request_hash, status_code, response JSONB, created_at)
app.watchlists       (id, user_id, name, version /*optimistic CC*/, ...)
```

---

## 4. ADR template

The canonical template lives in `.claude/skills/adr-writer/SKILL.md`. Use that skill to write ADRs.

---

## 5. Mapping to milestones (complements the plan in `RESEARCH.md`, section 5)

| Milestone | Ideas to implement | ADRs to write |
|---|---|---|
| M0 Foundation | 1, 2, 3, 10 (API /v1, Alembic), 17 (Clock port), 18 (testcontainers/hypothesis setup) | 001, 002, 003, 010 |
| M1 Ingestion | 4, 5, 6 (bitemporal model), 7 (append-only), 8 (upserts), 11, 12, 15 (indexes), 16 (constraints, quarantine) | 004, 005, 006, 007, 008, 011, 012, 015, 016 |
| M2 News + sentiment | 6 (`published_at` vs `known_at`), 8 (dedup via `url_hash`), 1 (sentiment as derived data with `model_version`) | — |
| M3 Features + macro | 6 (`as_of()` + hypothesis test), 17 (exchange calendar), FRED vintages | 019 |
| M4 Signals + backtest | 9 (Parquet snapshot, determinism), 15 (DuckDB), 7 (views), 19b (research protocol, pivot to risk) | 009, 020 |
| M5 Risk & sizing | 18 (risk invariants in hypothesis) | — |
| M6 AI explain | 5 (load shedding on `/explain`), 3 (TTFT SLO), 19 (grounding), 14 (outbox) | 014, 018 |
| M7 Frontend | 8 (Idempotency-Key), 13 (ETag/If-Match), 14 (SSE → invalidate), 16 (staleness badge), 10 (OpenAPI types, oasdiff) | 013 |
| M8 Wrap-up | 3 (load test p50/p95/p99), 16 (data quality screen), 19, 20 ("what we don't do" table in README) | 017 |

---

## 6. CV and interview material

**CV line (template; fill in measured numbers):**
> *Market Signal Copilot: full-stack (FastAPI, React/TS, PostgreSQL, Redis). Architecture based on ideas from "Designing Data-Intensive Applications" (2nd ed.): a bitemporal data model with point-in-time computation (property-based tests ruling out look-ahead bias), an immutable system of record with rebuildable derived data (full rebuild in __ min with no network calls), resilient ingestion from 5 free APIs (token bucket, circuit breaker, fallback, fencing tokens), end-to-end idempotent API (Idempotency-Key from React). API p95 __ ms, __ ADRs, __% coverage.*

**5 interview stories (about 2 minutes each, shaped as problem → DDIA idea → decision → evidence):**
1. **Look-ahead bias = event time vs processing time** (idea 6). The strongest one, tell it first.
2. **Free APIs with hard limits** → retry storms, token bucket, circuit breaker (idea 5).
3. **A zombie worker overwrote data** → leases + fencing tokens (idea 11).
4. **A double click started two backtests** → end-to-end idempotency (idea 8), from React down to a `UNIQUE` constraint.
5. **Why not Kafka or microservices** → load estimation and single-node (ideas 2, 20).

**Questions I must answer without notes:**
- How does `known_at` differ from `event_time`, and what happens if I mix them up?
- Why isn't a Redis lock enough, and what is a fencing token?
- Why p99 and not the average? What is tail latency amplification and how do I avoid it?
- What if the worker dies between writing signals and sending the notification?
- How do I ship a schema change with zero downtime (expand/contract)?
- At what scale would this project stop working on a single Postgres, and what then?

---

## 7. Checklist before closing each milestone

- [ ] The ideas assigned to the milestone (section 5) are implemented **and** have evidence (test, metric or script)
- [ ] The milestone's ADRs are written, with "DDIA reference" and alternatives
- [ ] README table "Architecture: inspired by DDIA" updated
- [ ] Numbers (latencies, timings, anomaly counts) measured and recorded in `docs/perf/` or the README, with no invented values
- [ ] UI consequences implemented in React (rule 7)
- [ ] `git status`: no PDF, `.env` or raw data in the commit
