# CLAUDE.md: market-signal-copilot

Always-on context for Claude Code in this repository. Read it at the start of every session.

## 1. What this project is

**Market Signal Copilot**: an AI-assisted signal and risk engine for **US-listed stocks only** (NYSE/Nasdaq, S&P 500 universe, USD, NYSE calendar). Non-US markets are out of scope by design. Don't add other exchanges, currencies or FX logic. It tells the user *what* to look at, *when*, *how much* (position sizing) and *with what risk*. Signals combine technical features, news sentiment (FinBERT) and macro context, validated by walk-forward backtests, and are explained by an LLM (Claude, tool use).

**Why it exists:** a portfolio/CV project for **mid/senior full-stack Python** roles. It must demonstrate architecture, testing, error handling, documentation and deliberate technical decisions (system design), not feature count. Scope is about **100 commits**. It is explicitly **inspired by *Designing Data-Intensive Applications* (2nd ed.)**.

It is an educational/research tool. It is **not investment advice**, and the UI and README must say so.

## 2. Sources of truth (read before acting)

| File | Purpose |
|---|---|
| `DDIA_PLAYBOOK.md` | **Primary design guide.** 20 DDIA ideas mapped to concrete decisions, evidence and milestones. Read the relevant ideas before every milestone and every architectural decision. |
| `RESEARCH.md` | Data provider research (free APIs, limits), the chosen project idea, the M0–M8 milestone outline. |
| `IMPLEMENTATION_PLAN.md` | **The build order.** 112 steps, each one module + tests + one commit, with the commit subject. Work through it in order and tick off steps as they're done. |
| `docs/adr/` | Architecture Decision Records. Write them with the `adr-writer` skill. |
| `docs/nfr.md` | Nonfunctional requirements and SLOs (created in M0). |
| `.claude/skills/` | Project skills: `adr-writer`, `fastapi-expert` (with project overrides), `code-documenter`, `git-commit-message` (with project overrides), `readme` (README standard). |
| `README.md` | Public face of the project. Keep it honest: planned features stay labeled as planned until shipped. The DDIA inspiration stays at the top. Update it when a milestone lands (use the `readme` skill in review mode). |

**Precedence on conflict:** `DDIA_PLAYBOOK.md` > this file > skills > general habits.

## 3. Language

- **Everything in the repo is in English**: code, comments, docstrings, commit messages, PR descriptions, ADRs, docs, UI text, test names.
- Chat with the user may be in Polish. Answer in the user's language, but write repo artifacts in English.
- Exception: `notes/` holds the user's private notes (gitignored, never committed). Files there may be in Polish.

## 4. Architecture rules (non-negotiable)

1. **Modular monolith, hexagonal.** `api/` (FastAPI routers, HTTP concerns only) → `services/` (use cases) → `domain/` (pure logic, no I/O). External systems (data providers, LLM, clock) sit behind `typing.Protocol` ports in `ports/` with adapters in `adapters/`. Domain code never imports adapters, FastAPI or SQLAlchemy.
2. **System of record vs derived data.** `raw.*` tables are append-only (no UPDATE/DELETE). `derived.*` must be rebuildable from `raw` with no network calls. Every derived row carries lineage (`pipeline_version`, `input_snapshot_id`, `computed_at`).
3. **Bitemporal, point-in-time.** Every raw fact has `event_time` and `known_at` (set by the DB). Feature code reads raw data **only** through `as_of(t)`. Never write code that could leak future information into the past.
4. **No external API calls on a user request path.** The API serves precomputed data from our DB. The only exception is `/explain` (LLM), which is streamed (SSE) and load-shed.
5. **Network = unreliable.** Explicit timeouts on every client. Typed transient/permanent errors. Retry only idempotent operations, with exponential backoff + jitter. Per-provider token bucket and circuit breaker. Provider fallback chain.
6. **Idempotency end to end.** Ingestion uses natural-key upserts. Mutating endpoints require `Idempotency-Key`, which React generates when the form opens. Updates use `ETag`/`If-Match`.
7. **Time.** Store `timestamptz` in UTC. Measure durations with a monotonic clock. Get "now" only via the injected `Clock` port. Trading days come from the exchange calendar.
8. **Simplicity.** No new infrastructure component (Kafka, Temporal, microservices, sharding, replication) without an ADR. The default answer is no, with a written trigger for when it becomes yes.
9. **LLM never computes numbers.** It calls deterministic tools and explains their output. A grounding check verifies that every number in an answer comes from a tool result.

## 5. Tech stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic, PostgreSQL, Redis, ARQ worker, httpx, tenacity, structlog, OpenTelemetry, Prometheus client.
- **Analytics/ML:** pandas, numpy, scipy, statsmodels, scikit-learn, LightGBM, pandera, PyPortfolioOpt, DuckDB + pyarrow (Parquet snapshots), exchange_calendars.
- **AI:** transformers + FinBERT (PyTorch by default: ONNX was ~3x slower on Apple Silicon, see `docs/perf/finbert.md`; ONNX export kept for torch-free images), Anthropic SDK (latest Claude models), sentence-transformers + pgvector (optional).
- **Frontend:** React + TypeScript (strict) + Vite, TanStack Query, lightweight-charts, Recharts, typed client generated from OpenAPI (`openapi-typescript`).
- **Infra:** Docker Compose, GitHub Actions, pydantic-settings + `.env`.
- Auth, if added: PyJWT + pwdlib (argon2). Never python-jose or passlib.

## 6. Code standards

- **Python:** full type hints, `mypy --strict` clean, `ruff` (lint + format). Async for all I/O. Pydantic v2 syntax only (`ConfigDict`, `field_validator`). `X | None`, not `Optional[X]`. Google-style docstrings on public functions and classes. Dependency injection with `Annotated[..., Depends(...)]`.
- **Errors:** a domain exception hierarchy, mapped to RFC 9457 Problem Details in a single exception-handler layer. No bare `except`. No `HTTPException` inside services or domain code.
- **Config:** everything via pydantic-settings. No hardcoded limits, URLs or secrets. Provider rate limits live in config.
- **Logging:** structured JSON (structlog) with request/job IDs. Never log secrets or full API keys.
- **TypeScript:** `strict: true`. No `any` without a comment explaining why. Server state lives in TanStack Query, never duplicated into local state. Every async UI has loading, empty and error states.

## 7. Testing rules

- `pytest` + `pytest-asyncio`. Real Postgres/Redis via `testcontainers` for integration tests. **Never mock the database.**
- HTTP to providers: `respx` / VCR fixtures. **Tests never hit the real network.**
- `hypothesis` for invariants: no look-ahead, risk metric properties, encoding round-trips.
- Fault-injection tests for timeouts, 429, 5xx, provider outage → fallback, zombie worker → fenced off, crash mid-job → resume.
- LLM tests use a fake `LLMProvider`. No real LLM calls in CI.
- Frontend: Vitest + Testing Library. Playwright for 1–3 critical E2E flows.
- Coverage gate in CI (target ≥85% for `domain/` and `services/`).
- A feature isn't done until its tests pass locally **and** in CI.

## 8. Git workflow

- Conventional Commits: `feat(scope): ...`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `perf`. Small, focused commits (the budget is about 100 in total).
- Write commit messages with the `git-commit-message` skill: subject ≤ 50 chars, imperative, body explains *why*.
- When a commit implements a playbook idea, add a trailer such as `DDIA: ch9 fencing tokens`. Keep it out of the subject.
- Work on feature branches, never commit directly to `main` once M0 is merged. Open PRs, even solo.
- Commit or push only when the user asks.
- **Never commit:** `*.pdf` (the DDIA book is in the working directory), `.env`, API keys, raw downloaded market data, Parquet snapshots. Check `git status` before every `git add`.

## 9. Honesty rules

- **Never invent metrics.** Every number in the README or ADRs comes from a script in the repo (`scripts/bench_*.py`, load tests, eval scripts) and can be reproduced. Mark anything unmeasured as `TODO(measure)`.
- Backtests always include transaction costs and a benchmark, and are reported honestly even if they underperform.
- Paraphrase DDIA. Never paste passages from the book. Cite chapter and page.

## 10. Definition of done (per milestone)

Run the checklist in `DDIA_PLAYBOOK.md` section 7. In short: ideas implemented with evidence, ADRs written, README DDIA table updated, numbers measured, UI consequences implemented, CI green, nothing sensitive committed.

## 11. Commands

Run from the repo root (Docker must be running for `up` and integration tests):

| Command | What it does |
|---|---|
| `make up` / `make down` | start / stop Postgres, Redis and the API (`localhost:8000`) |
| `make migrate` | apply Alembic migrations inside the API container |
| `make lint` | ruff + `mypy --strict` |
| `make fmt` | auto-format |
| `make test` | all backend tests (integration tests start containers via testcontainers) |
| `make test-unit` | unit tests only, no Docker needed |

Backend tooling is `uv` (in `backend/`). Add dependencies with `uv add <pkg>` / `uv add --dev <pkg>`.

## 12. Current status

- [x] Research and idea selection (`RESEARCH.md`)
- [x] DDIA playbook (`DDIA_PLAYBOOK.md`)
- [x] Project skills installed (`.claude/skills/`)
- [x] Step-by-step implementation plan (`IMPLEMENTATION_PLAN.md`)
- [x] M0 Foundation
- [x] M1 Ingestion (optional step 1.21 skipped: needs the full dataset)
- [x] M2 News + sentiment
- [x] M3 Features + macro
- [x] M4 Signals + backtest
- [ ] M5 Risk & sizing
- [ ] M6 AI explain
- [ ] M7 Frontend
- [ ] M8 Wrap-up

Update this list when a milestone is finished.

### Work in progress (branch `m4-ml-quality`, paused 2026-11-27)

Goal: the return model lost to the rule and to SPY in the first backtest, so the
app is pivoting to what ML does well here (volatility forecasts and calibrated
probabilities for M5 sizing), and the process is documented in
`docs/engineering-journal.md`. Only measured results go into docs.

Done: point-in-time index membership, rank IC, evaluation windows, feature set v2,
volatility model (`docs/results/volatility.md`), FRED windowed fetch, yfinance NaN
fix, free-tier rate-limit headroom, news/sentiment CLI. Data in the local DB:
729 stocks 2012-2025, FRED vintages; snapshot `18bc300288fe2cbb` in
`backend/data/snapshots/` (gitignored).

Next, in order:
1. Rerun the model selection: `cd backend && uv run python ../scripts/research_ml.py
   --snapshot 18bc300288fe2cbb` (about 1 h). Writes `docs/results/ml-research.md`.
2. Holdout once, for the selected variant only: same command with `--holdout <variant>`.
3. Write ADR-020 (pivot: forecast risk, not returns) and finish journal entry 7.
4. README: "How this project evolved" section at the top, linking the journal.
5. Update IMPLEMENTATION_PLAN M5 (volatility model feeds vol targeting), merge
   `m4-ml-quality` into `main`.

Free-tier facts learned: Finnhub free news covers only the trailing year;
FRED caps 2,000 vintage dates per request; Tiingo also caps 500 symbols/month.
API keys live in `backend/.env` (gitignored), never in `.env.example`.
