# Research: AI market assistant, a CV project (mid/senior)

> As of 2026-11-25. Free-tier limits change often, so **check the provider's pricing page** before implementing an adapter. Some numbers come from blogs and aggregators rather than official docs. Those are marked ⚠️.

---

## 1. TL;DR

- **Free data is enough** for a solid project built on EOD (daily) data plus news and fundamentals. **Free real-time data isn't realistic**, and the project must not depend on it.
- **The key architectural problem is data, not AI.** Every free API has different limits, formats and reliability (yfinance can block an IP for hours). An ingestion layer with fallback, caching, rate limiting and data quality validation is what makes the project read as "mid/senior".
- **Scope decision (2026-11-25): US-listed stocks only** (NYSE/Nasdaq, S&P 500 universe, USD). The US is the niche where free data is deepest and most official: SEC EDGAR (filings, XBRL fundamentals, 8-K events), FRED (macro), long daily price histories, and plenty of news APIs. Going single-market also removes FX, multi-calendar and multi-currency complexity, which keeps the ~100-commit budget focused on the data-system design. The Warsaw Stock Exchange (GPW) was evaluated and dropped: official data is paid, free sources are unofficial (yfinance `.WA`, Stooq with a CAPTCHA-gated key), and current reports (ESPI/EBI) have no free API. See section 8.
- **Recommended idea: #1 "Signal & Risk Copilot"** (section 4). It answers *what, when, how much and at what risk*, and produces measurable results (backtest, model accuracy, latency, reduction in API calls).

---

## 2. Data sources: overview

### 2.1 Prices (OHLCV)

| Provider | Free limit | Coverage | Pros | Cons | Role in project |
|---|---|---|---|---|---|
| **yfinance** (unofficial Yahoo) | none published; IP blocks on abuse (`YFRateLimitError`), sometimes >24h | US stocks and ETFs, decades of history | no key, huge coverage, pandas-friendly | unofficial, breaks when Yahoo changes, ToS "personal use" | **fallback** for prices |
| **Tiingo** | 50 req/h, 1000 req/day, 1 GB/month | US EOD (long history), IEX intraday, crypto, FX | stable, official, good EOD quality | low hourly limit; `close` and `adjClose` differ (splits) | **primary US EOD source** |
| **Alpaca** (Basic, free) | 200 req/min | US: real-time IEX (WebSocket), full market 15-min delayed (REST), crypto | high limit, WebSocket, **free paper trading** | US only | intraday/"live" demo, optional paper trading |
| **Massive** (formerly Polygon.io) | 5 req/min, EOD, 2 years of history | US | clean API, good docs | very low free limit | optional 3rd provider |
| **Finnhub** | ~60 req/min ⚠️ | US quotes (delayed), profiles, news, earnings calendar | high limit | candle history limited on free | quotes + news |
| **Alpha Vantage** | 25 req/day ⚠️ (sources disagree) | US, FX, crypto, 50+ built-in indicators, official MCP server | ready-made technical indicators | the limit practically rules out scanning | not as a primary source |
| **Twelve Data** | ~800 req/day, 8 req/min ⚠️ | global | many markets | free is non-commercial only; fundamentals lagged a year in one test | skip |

### 2.2 Fundamentals and filings

| Provider | Free limit | What it gives | Notes |
|---|---|---|---|
| **SEC EDGAR** (`data.sec.gov`) | 10 req/s, `User-Agent` with contact required | `companyfacts` (XBRL: revenue, EPS, debt…), `submissions`, full text of 10-K/10-Q/8-K | **official, free, no key**. Great for RAG. US companies only |
| **Financial Modeling Prep** | 250 req/day, 500 MB/30 days | statements, ratios, profiles, calendars | free: ~5 years of prices and 5 quarters of statements. 429 when over the limit |
| **Finnhub** | as above | basic metrics, analyst recommendations, earnings calendar | some endpoints are premium |

### 2.3 News and sentiment

| Provider | Free limit | What it gives | Notes |
|---|---|---|---|
| **Marketaux** | ~100 req/day | news with ticker tagging and **sentiment -1..1**, 30+ languages | best free "ready-made sentiment" |
| **Finnhub company-news** | ~60 req/min ⚠️ | news per ticker | sentiment is likely premium |
| **Alpha Vantage NEWS_SENTIMENT** | 25 req/day | news + sentiment | limit too small for scanning |
| **SEC EDGAR 8-K** | 10 req/s | corporate events (important!) | hard, official "news" |

### 2.4 Macro

| Provider | Limit | What it gives |
|---|---|---|
| **FRED** (St. Louis Fed) | 120 req/min, free key | 800k+ series: Fed funds rate, CPI, 10Y-2Y spread, VIX, unemployment. Ideal for "market regime". ALFRED adds historical vintages, which is exactly what point-in-time features need |

### 2.5 AI models (no paid data needed)

| Component | Tool | Why |
|---|---|---|
| News sentiment | **FinBERT** (`ProsusAI/finbert`, HF, ~1.6M downloads/month), exported to ONNX for fast CPU inference | local, free, **measurable** (evaluation on Financial PhraseBank: accuracy/F1) |
| Reasoning / explanations / RAG | **Claude API** (tool use + structured outputs) | the LLM **doesn't compute numbers**. It calls deterministic tools (risk engine, backtest) and explains the results |
| Classic ML | scikit-learn / LightGBM | direction or volatility model on technical, sentiment and macro features. Walk-forward validation |
| RAG embeddings | local sentence-transformers + pgvector | search across 10-K/10-Q |

### 2.6 Recommended data stack (all $0)

```
EOD prices      : Tiingo (primary) → yfinance (fallback)
Intraday/live   : Alpaca IEX WebSocket (optional)
Fundamentals    : SEC EDGAR companyfacts (+ FMP for ratios)
Corporate events: SEC EDGAR 8-K
News+sentiment  : Finnhub (primary) → Marketaux (fallback) → FinBERT computed locally
Macro           : FRED / ALFRED
Calendar        : NYSE (exchange_calendars, XNYS)
```

**Design takeaway:** with limits of 50 req/h, 25 req/day and 100 req/day, the system **must** have: (1) a persistent EOD cache in Postgres (data after market close is immutable), (2) a per-provider rate limiter (token bucket in Redis), (3) a fallback chain with a circuit breaker, (4) scheduled ingestion instead of fetching on user request. This is your system design and your interview material.

---

## 3. Shared architecture skeleton (for all 3 ideas)

```
                ┌──────────────┐
  React (Vite,  │  Frontend    │  ← typed client generated from OpenAPI
  TS, TanStack) └──────┬───────┘
                       │ REST/JSON (+ SSE for LLM streaming)
┌──────────────────────▼──────────────────────────────────────┐
│ FastAPI (headless API, OpenAPI-first, versioned /v1)        │
│  api/  →  services/ (use cases)  →  domain/ (pure functions)│
│              │            │                                 │
│        ports (Protocol)   │                                 │
│   ┌──────────┴───┐   ┌────┴──────┐   ┌──────────────┐       │
│   │MarketData    │   │NewsPort   │   │LLMPort       │       │
│   │Tiingo/yf/... │   │Finnhub/...│   │Claude / fake │       │
│   └──────────────┘   └───────────┘   └──────────────┘       │
└───────┬───────────────┬───────────────────┬─────────────────┘
        │               │                   │
   PostgreSQL       Redis (cache,     Worker (ARQ/Celery):
   (+TimescaleDB/   rate limit,       scheduled ingestion,
    pgvector)       locks)            backtests, FinBERT scoring
```

**Technical decisions (each a separate ADR in `docs/adr/`):**

1. **Hexagonal / ports & adapters.** Each data provider is an adapter behind a `Protocol`. Tests use fakes, and switching providers doesn't touch the domain.
2. **Headless.** All logic lives in the API, and React is one of its clients. Optional 2026 bonus: expose the same service layer as an **MCP server**, i.e. "an AI agent can use my system". A good interview point.
3. **Resilience.** Async `httpx` + `tenacity` (retry with exponential backoff + jitter, only for 429/5xx), a circuit breaker per provider, a fallback chain, a distinction between transient and permanent errors.
4. **Rate limiting** in Redis (token bucket) per provider and per API key. Limits live in config, not code.
5. **Data quality.** `pandera` schemas on DataFrames (no gaps, high ≥ low, splits/adjusted close), a quality report per ticker.
6. **No look-ahead bias.** Point-in-time: features for day T use only data ≤ T. Property-based tests (`hypothesis`) verify it.
7. **LLM as an explanation layer, not a calculator.** Tool use + Pydantic structured output + validation. Every number in a response comes from a tool, and a test verifies it (grounding check).
8. **Observability.** `structlog` (JSON), OpenTelemetry tracing, Prometheus metrics (latency, cache hit rate, errors per provider, LLM token cost).
9. **Errors.** A uniform RFC 9457 (Problem Details) format, a domain exception hierarchy, mapping to HTTP in one place.
10. **API → TS contract.** `openapi-typescript`/`orval` generates types and hooks, and CI fails on contract drift.

**Shared stack:**
- Backend: Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic, PostgreSQL, Redis, ARQ, httpx, tenacity
- Analytics: pandas (or polars on the hot path), numpy, scipy, statsmodels, scikit-learn, LightGBM, PyPortfolioOpt/riskfolio-lib, `ta`
- AI: transformers + FinBERT (ONNX Runtime), Anthropic SDK (Claude), sentence-transformers, pgvector
- Tests: pytest, pytest-asyncio, hypothesis, respx/VCR.py (recorded API responses), testcontainers (real Postgres/Redis), Playwright (1–3 E2E tests), Vitest + Testing Library
- Quality: ruff, mypy `--strict`, pre-commit, coverage gate in CI
- Infra: Docker Compose, GitHub Actions (lint → test → build), `.env` + pydantic-settings
- Frontend: React + TypeScript + Vite, TanStack Query, `lightweight-charts` (TradingView, Apache 2.0) for candles, Recharts for metrics

---

## 4. Top 3 ideas

### 🥇 Idea 1 (RECOMMENDED, CHOSEN): **Signal & Risk Copilot**
*"What, when, how much and at what risk": signals from prices + news sentiment, validated by backtests, with position sizing and an AI explanation.*

**User flow:**
1. Picks a watchlist of US stocks (e.g. 30 S&P 500 names).
2. Gets a **daily signal ranking**: direction, strength, confidence, horizon.
3. For each signal sees **how much** (suggested position size from volatility targeting / fractional Kelly at a given portfolio risk), **risk** (ATR-based stop, expected drawdown, VaR) and **why** (feature contributions + top news + LLM explanation).
4. Can view a **strategy backtest** with transaction costs vs a benchmark (SPY) and compare variants.

**Modules (scope):**
| Module | Contents |
|---|---|
| Ingestion | Tiingo, yfinance, Finnhub, SEC EDGAR, FRED adapters. Scheduling, cache, rate limiter, fallback, pandera validation |
| Features | technical indicators (momentum, RSI, ATR, MA cross, volatility), FinBERT sentiment aggregated daily per ticker (with decay), macro regime (FRED: VIX, 10Y-2Y spread) |
| Signal engine | (a) rule-based baseline, (b) LightGBM model with **walk-forward** (expanding window), probability calibration |
| Backtester | custom, vectorized (pandas/numpy): costs and slippage, Sharpe, Sortino, CAGR, max DD, hit rate, turnover. Comparison with buy & hold |
| Risk & sizing | vol targeting, fractional Kelly with a cap, ATR stop, per-sector exposure limit, historical VaR/CVaR |
| AI explain | Claude with tool use: `get_signal`, `get_backtest`, `get_news`, `get_risk`. Structured output "thesis / risks / what invalidates the signal". Streamed via SSE |
| API + UI | `/v1/signals`, `/v1/backtests`, `/v1/tickers/{id}`, `/v1/explain`. Dashboard, ticker page, backtest screen |

**Measurable CV results (you measure them yourself and invent nothing):**
- FinBERT on Financial PhraseBank: accuracy / macro-F1, plus ONNX vs PyTorch latency (e.g. "x-fold faster CPU inference")
- Walk-forward backtest with costs: Sharpe, max DD vs benchmark. **Honest**, even if it doesn't beat the market. The value is the methodology (no look-ahead, costs included)
- Reduction in external API calls thanks to the EOD cache (e.g. "-9x% requests"), cache hit rate
- p95 latency of `/signals` (e.g. via k6/locust)
- Availability: fallback keeps data flowing when a provider fails (chaos test: primary disabled)
- Test coverage (e.g. ≥85% of domain), mypy strict, N ADRs

**Sample CV entry (template; fill in measured numbers):**
> *Designed a headless analytics platform (FastAPI, React, PostgreSQL, Redis) combining technical signals with news sentiment (FinBERT/ONNX, acc. __% on Financial PhraseBank) and an LLM (Claude, tool use) to explain recommendations. A resilient ingestion layer over 5 providers (fallback, circuit breaker, token-bucket rate limiting) cut external API calls by __% and kept data available during provider outages. Walk-forward backtester with transaction costs; API p95 < __ ms; __% coverage, mypy strict, 8 ADRs.*

**Project risk:** medium. The biggest trap is over-engineering the ML model. Stick to 1 model and 1 baseline.

---

### 🥈 Idea 2: **Portfolio Risk Analyst**
*"How much and at what risk": analysis of an existing US stock portfolio, stress tests and optimization, with an AI analyst.*

**User flow:** imports a portfolio (broker CSV, e.g. IBKR/Schwab, or manual entry) and gets:
- risk metrics: volatility, beta, VaR/CVaR (historical, parametric, **Monte Carlo**), max DD, correlations, sector concentration
- **stress scenarios**: "2008", "COVID 03/2020", "rates +200 bp" (FRED), per-factor shocks
- **optimization**: efficient frontier (PyPortfolioOpt), risk parity, rebalancing with costs
- AI chat ("what's my biggest risk?", "what if I sell X?"). The LLM calls the risk engine as tools and answers only with tool-produced numbers

**Strengths:** shows financial math and computation well (vectorized 10k-path Monte Carlo, timed), messy CSV parsing (validation, error handling). **Measurable:** MC simulation time (numpy vs naive), VaR accuracy in a backtest (Kupiec test: number of exceedances), LLM grounding rate.

**Weakness:** answers "how much and what risk" more than "what and when".

**Project risk:** low. The easiest to finish within ~100 commits.

---

### 🥉 Idea 3: **Filings Intelligence (RAG on SEC EDGAR)**
*"What": fundamental analysis of US companies from 10-K/10-Q/8-K filings, with source citations.*

**User flow:**
- fundamental screener on XBRL data (`companyfacts`): revenue growth, margins, debt, FCF. Filters and ranking
- "what changed quarter over quarter": a diff of the *Risk Factors* / *MD&A* sections between filings, summarized by the LLM **with citations** (link to the paragraph)
- alerts on new 8-Ks for the watchlist (worker polling EDGAR at 10 req/s)
- questions about a filing (RAG: section-based chunking, pgvector, hybrid BM25 + embedding search, reranking)

**Strengths:** the most "AI engineering" idea (RAG, evaluation). **Measurable:** an evaluation set (e.g. 100 questions with answers) → retriever recall@k, faithfulness / share of answers with a correct citation, token cost per query, cost reduction from prompt caching.

**Weakness:** weaker link to "when" and timing. Less of a "market bot", more of a "filings analyst".

**Project risk:** medium. RAG quality needs iteration.

---

### Comparison

| Criterion | 1. Signal & Risk | 2. Portfolio Risk | 3. Filings RAG |
|---|---|---|---|
| Fits the brief (what/when/how much/risk) | ★★★★★ | ★★★☆☆ | ★★☆☆☆ |
| System design / data engineering | ★★★★★ | ★★★☆☆ | ★★★★☆ |
| AI/ML for the CV | ★★★★☆ | ★★★☆☆ | ★★★★★ |
| Measurable CV numbers | ★★★★★ | ★★★★☆ | ★★★★☆ |
| Risk of exceeding 100 commits | medium | low | medium |

**Recommendation:** Idea 1 (chosen). If time allows, borrow only the "portfolio risk" view from idea 2 (VaR + correlations), since idea 1 builds the risk engine anyway.

---

## 5. ~100-commit plan for idea 1

> Outline only. The detailed step-by-step plan (module + tests + commit per step) is in [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).

| Milestone | ~Commits | Scope | Definition of Done |
|---|---|---|---|
| **M0 Foundation** | 10 | repo, hexagonal structure, Docker Compose (PG, Redis), pydantic-settings, ruff/mypy/pre-commit, CI, healthcheck, Problem Details, structlog, ADR-001..003 | `docker compose up` works, CI green |
| **M1 Ingestion** | 20 | `MarketDataProvider` port, Tiingo / yfinance adapters, S&P 500 universe with delisted names, rate limiter (Redis), retry + circuit breaker, fallback chain, DB models + Alembic, EOD cache, pandera, worker + scheduling, VCR + testcontainers tests | 30 tickers × 10 years in the DB, "primary down → fallback" test |
| **M2 News + sentiment** | 12 | Finnhub/Marketaux adapter, deduplication, ticker mapping, FinBERT → ONNX, batch scoring in the worker, PhraseBank evaluation (script + report) | model metrics in `docs/`, daily sentiment per ticker |
| **M3 Features + macro** | 10 | technical indicators, FRED (regime), sentiment aggregation, hypothesis tests for look-ahead | point-in-time feature store (table) |
| **M4 Signals + backtest** | 16 | rule-based baseline, LightGBM walk-forward, calibration, vectorized backtester with costs, metrics, benchmark comparison, report | backtest results reproducible with one command |
| **M5 Risk & sizing** | 8 | vol targeting, capped Kelly, ATR stop, exposure limits, VaR/CVaR | every signal has a size and a risk |
| **M6 AI explain** | 8 | `LLMProvider` port, tools, structured output, SSE stream, grounding check (numbers in answer ⊆ numbers from tools), fake LLM in tests, cost limit | `/v1/explain` with tests and no network |
| **M7 Frontend** | 12 | Vite + TS, types from OpenAPI, signal dashboard, ticker page (candles + signals + news), backtest screen, AI chat, error and loading states | 3 screens + Playwright E2E |
| **M8 Wrap-up** | 6 | load test (k6/locust) + results in README, Prometheus metrics, diagrams (C4), README with a GIF, disclaimer, ADRs | README ready for recruiters |

About 102 in total. Small commits, Conventional Commits convention (`feat(ingestion): add tiingo adapter`), PRs even when working solo (shows the process).

---

## 6. Pitfalls and notes

- **Legal:** an educational and research project, **not investment advice**. A disclaimer in the UI and README. Personalized investment advice is regulated (e.g. by the SEC under the Investment Advisers Act in the US, and by MAR in the EU), so don't publish it as a recommendation service.
- **Data licenses:** yfinance is unofficial (personal use). Don't commit raw data to the repo, only code and minimal recorded fixtures. SEC EDGAR requires a `User-Agent` with contact details.
- **Look-ahead and survivorship bias:** classic mistakes. Using today's S&P 500 members for a 20-year backtest silently drops every company that failed or was removed. Keep delisted tickers and point-in-time index membership where available, and describe the remaining bias honestly in the README. A fintech recruiter will appreciate it.
- **Don't promise "beats the market".** An honest backtest with costs (even one that loses to the benchmark) + correct methodology > suspiciously good results.
- **API keys:** `.env` outside the repo, `.env.example` in the repo, secrets in GitHub Actions.
- **CV numbers:** only report what you measured. Keep measurement scripts in the repo (`scripts/bench_*.py`) so they can be reproduced in an interview.

---

## 7. Sources

- Free API comparisons 2026: [dev.to/tildalice: free stock APIs 2026](https://dev.to/tildalice/free-stock-apis-2026-setup-cost-rate-limits-tested-2o34), [dev.to/nexgendata](https://dev.to/nexgendata/best-free-stock-market-apis-and-data-tools-in-2026-a-developers-honest-comparison-1926), [dev.to/tildalice: yfinance alternatives](https://dev.to/tildalice/yfinance-alternatives-2026-7-free-apis-compared-o4g)
- yfinance rate limit: [GitHub issue #2422](https://github.com/ranaroussi/yfinance/issues/2422), [discussion #2431](https://github.com/ranaroussi/yfinance/discussions/2431)
- Tiingo: [documentation](https://api.tiingo.com/documentation), [Forex/plans](https://api.tiingo.com/products/forex-api)
- Alpaca: [Market Data API](https://docs.alpaca.markets/docs/about-market-data-api), [forum: free limits](https://forum.alpaca.markets/t/what-is-the-api-call-limit-for-free-tier-market-data/5708)
- Massive (Polygon): [rebrand](https://www.einpresswire.com/article/863823068/polygon-io-is-now-massive), [pricing (aggregator)](https://apicostcalc.com/blog/polygon-massive-rebrand-api-pricing.html)
- SEC EDGAR: [Accessing EDGAR Data](https://www.sec.gov/edgar/searchedgar/accessing-edgar-data.htm), [rate control](https://www.sec.gov/oit/announcement/new-rate-control-limits)
- FMP: [limits](https://site.financialmodelingprep.com/insights/platform/what-happens-when-you-hit-your-fmp-api-limit), [FAQ](https://site.financialmodelingprep.com/faqs)
- FRED: [apis.io rate limits](https://apis.io/rate-limits/fred/fred-rate-limits/)
- News: [Marketaux (freeapihub)](https://freeapihub.com/apis/marketaux), [QVeris: financial news APIs](https://qveris.ai/guides/financial-news-api-for-ai-agents/)
- FinBERT: [ProsusAI/finbert](https://huggingface.co/ProsusAI/finbert)

---

## 8. Evaluated and dropped (out of scope)

Kept for the record, so the scope decision can be revisited with facts.

| Source | Why it was considered | Why it was dropped |
|---|---|---|
| Warsaw Stock Exchange (GPW) data | second market | official data is paid; free sources unofficial; no free ESPI/EBI reports API |
| Stooq | best free GPW history | API key via CAPTCHA since 2026, daily quota, informal API |
| NBP API (National Bank of Poland) | PLN/USD conversion | not needed in a USD-only scope |
| CoinGecko | crypto | out of the US-stocks niche |

Sources: [Stooq Q API (apis.io)](https://apis.io/apis/stooq/stooq-q-api/), [pandas-datareader issue #1012](https://github.com/pydata/pandas-datareader/issues/1012), [GPW 2025 price list](https://www.gpw.pl/pub/GPW/files/PDF/cennik/cennik_2025.pdf), [ESPI vs EBI (SII)](https://www.sii.org.pl/5986/ochrona-praw/eksperci-sii-radza/co-to-jest-espi-i-ebi.html), [api.nbp.pl](https://api.nbp.pl/en.html), [CoinGecko pricing](https://coingecko.com/api/pricing)
