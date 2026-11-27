# Feature catalog

Feature set **`v2`**, produced by `features@2` (`backend/src/copilot/features/build.py`).
One row per (instrument, NYSE session) in `derived.features`.

## How a row is computed

A row for session **T** is built from two cutoffs (see [ADR-019](adr/019-knowledge-cutoff-and-vintages.md)):

- **Event-time cutoff: the close of T** (from the NYSE calendar, early closes included).
  Bars up to T, news published by the close, macro vintages public by the close.
- **Knowledge cutoff: K**, the moment the pipeline read its inputs. Only facts we had
  stored by K (`known_at <= K`). K is stored on the row as `knowledge_cutoff`.

Facts learned after K, or about events after T, cannot change the row. This is
checked by property tests (`tests/unit/test_feature_rows.py`,
`tests/unit/test_indicators.py`, `tests/unit/test_macro_regime.py`) and end to end on
a real database (`tests/integration/test_feature_pipeline.py`).

Values are rounded to 10 significant digits, so float noise never looks like a data
change. A value that can't be computed yet (too little history) is `null`.

## Technical (`domain/indicators.py`)

All on split- and dividend-adjusted prices. Every indicator uses a fixed window, so a
session's value doesn't depend on how much history was loaded.

| Feature | Definition | Window |
|---|---|---|
| `ret_1d`, `ret_5d`, `ret_21d` | log return of the adjusted close over 1, 5, 21 sessions | 2–22 bars |
| `mom_12_1` | log return from t-252 to t-21 (skips the last month's reversal) | 253 bars |
| `rsi_14` | Cutler's RSI: share of average gain in average absolute change, 0–100, 50 when flat | 15 bars |
| `atr_14_pct` | simple mean of true range over 14 sessions, divided by the close | 15 bars |
| `ma_cross_50_200` | SMA(50) / SMA(200) − 1 | 200 bars |
| `vol_21d` | annualized standard deviation of daily log returns (×√252) | 22 bars |
| `ret_63d` | log return over 63 sessions (about 3 months) | 64 bars |
| `high_52w_dist` | close / highest close of the last 252 sessions − 1, in [−1, 0] | 252 bars |
| `volume_ratio_21_63` | mean volume over 21 sessions / mean over 63 | 63 bars |
| `amihud_21` | log(1 + mean of \|daily return\| per $1M traded), illiquidity | 22 bars |
| `beta_63` | rolling beta of daily returns to SPY | 64 bars |
| `idio_vol_63` | annualized volatility of returns not explained by SPY (beta-adjusted) | 64 bars |

`v2` added the last six (52-week-high proximity, attention, illiquidity and the
low-idiosyncratic-volatility effect are documented in the asset-pricing
literature). `beta_63` and `idio_vol_63` need the benchmark's bars, read
point-in-time like every other input.

Wilder's RSI/ATR and EMAs are deliberately not used: their recursive smoothing depends
on the first bar loaded, so a live run and a rebuild would disagree.

## News sentiment (`features/sentiment.py`)

| Feature | Definition |
|---|---|
| `sentiment` | decay-weighted mean FinBERT score in [−1, 1] of articles published in the 7 days before the close (1-day half-life); 0 without news |
| `news_count` | number of those articles |

Scores come from `derived.sentiment_scores` for the configured model version
(`COPILOT_SENTIMENT_MODEL_VERSION`).

## Macro regime (`domain/macro.py`)

From FRED/ALFRED vintages. A vintage published on day D counts from the end of D in
New York (ALFRED records no release hour), so a session never sees a value published
later that day.

| Feature | Series | Definition |
|---|---|---|
| `vix` | `VIXCLS` | latest published VIX close |
| `term_spread` | `T10Y2Y` | latest 10-year minus 2-year Treasury spread, percentage points |
| `curve_inverted` | `T10Y2Y` | 1.0 when the spread is negative, else 0.0 |
| `fed_funds_change_3m` | `DFF` | latest effective Fed funds rate minus the value ~91 days earlier |

## Completeness and corrections

`missing` lists sources that hadn't caught up with T at K; `incomplete` is true when it
is non-empty.

| Flag | Meaning |
|---|---|
| `prices` | no bar for T yet; values come from the latest bar (at most 7 days old) |
| `news` | no scored news fetch ran after the close of T |
| `macro` | a regime series is missing or more than 10 days stale |

When a later run computes different values or completeness, it appends the next
`version` of the row. Earlier versions are kept, so what was known at each cutoff can be
reproduced (`tests/integration/test_feature_corrections.py`).

## Lineage

| Column | Meaning |
|---|---|
| `feature_set_version` | the schema of `values` (`v2`) |
| `pipeline_version` | the code that computed them (`features@2`) |
| `input_snapshot_id` | hash of the raw inputs the run read for the symbol |
| `knowledge_cutoff` | K |
| `computed_at` | when the row was written |

## Adding a feature

Add it to `build_rows`, bump `FEATURE_SET_VERSION`, document it here, then
`make rebuild-derived`. Raw data is never refetched.
