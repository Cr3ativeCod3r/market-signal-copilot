# ADR-019: Knowledge cutoff, macro vintages and versioned feature corrections

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 12 "Reasoning About Time", p. 518–523 (event time vs processing time, straggler events, publishing corrections); ch. 1 "Systems of Record and Derived Data", p. 10

## Context

ADR-006 made raw data bitemporal. M3 turns it into features, which raises
four questions ADR-006 left open:

1. **Backfilled history.** Bars and news fetched today for 2015 carry
   `known_at` = today. A strict "as known at the close of T" read returns
   nothing for any historical T, so backtests would have no data.
2. **Macro revisions.** FRED values are revised. ALFRED gives each value's
   publication day (`realtime_start`) but no hour.
3. **Reproducibility.** A rebuild loads 20 years of bars, a daily run about
   one. Recursive indicators (Wilder's RSI/ATR, EMAs) depend on the first bar
   loaded, so the two would disagree on the same session.
4. **Stragglers.** On a given evening the bar for T, the news fetch or a macro
   series may simply not be there yet.

## Decision

- **Two cutoffs per row.** Event time is cut at the close of session T (NYSE
  calendar). Knowledge is cut at K, one instant per pipeline run, stored on
  every row as `knowledge_cutoff` (`pipelines/features.py`). The readers apply
  K in SQL; `features/build.py` applies the per-session event cutoff.
- **Macro vintages are point-in-time per session, even in backfills.**
  `raw.macro_observations` keys on (series, observation date, vintage date). A
  vintage counts from the end of its publication day in New York
  (`domain/macro.py::available_at`): up to one day conservative, never
  dependent on a release hour we don't know.
- **Fixed-window indicators only** (`domain/indicators.py`): Cutler's RSI, an
  SMA of true range. A session's value depends on at most 253 bars.
- **Completeness and corrections.** A row names lagging sources in `missing`
  (`prices`, `news`, `macro`). A later run that computes different values or
  completeness appends `version + 1`. Nothing is updated in place
  (`repositories/features.py`).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| K = close of T for every row | strictest no-look-ahead | backfilled history is invisible, so no backtest is possible | unusable until years of live data accumulate |
| Ignore `known_at` for features | simple | revisions and late news leak silently, and nothing records what a row knew | the bug ADR-006 exists to prevent |
| Use the latest macro values (no vintages) | one row per date | revised numbers leak into the past | ALFRED gives us vintages for free |
| Overwrite a feature row when late data arrives | one row per key | what a signal saw on the day can't be reproduced | breaks auditability of signals |
| Wilder/EMA indicators with a long warm-up | textbook definitions | differ in late decimals with load length, causing spurious corrections | fixed windows are exact and cheap |

## Consequences

- Backtests over backfilled history use prices and news **as known at K**.
  Look-ahead through event time is ruled out; look-ahead through *revisions*
  of prices and news is not, because we never saw the original versions.
  Macro data has no such gap. The backtest report states this limitation.
- Every feature row is reproducible from raw: same K and same raw data give the
  same values (`copilot rebuild` prints a digest before and after).
- Macro regime features lag by up to one extra day. Acceptable for slow
  regime variables.
- `derived.features` grows with corrections. Expected to be rare (a late bar
  or late news on the last session).

## Evidence

- `backend/tests/unit/test_feature_rows.py`: hypothesis property: facts known
  after K, or about events after T, never change the row for T
- `backend/tests/integration/test_feature_pipeline.py`: a bar revision, a
  late article and a new vintage appended after K leave the recomputed rows
  identical
- `backend/tests/unit/test_macro_regime.py`: later vintages never change an
  earlier day; the one-pass timeline matches the specification
- `backend/tests/unit/test_indicators.py`: causality property for every indicator
- `backend/tests/integration/test_feature_corrections.py`: a late bar and late
  news produce version 2, and version 1 is kept
- `backend/tests/integration/test_rebuild.py`: drop + rebuild with the network
  blocked gives an identical digest

## Revisit when

- A year of live, daily-fetched history exists: run backtests with
  K = close of T + 2 h on that period and compare with the backfilled results.
- Intraday data is added: release hours matter, and the end-of-day vintage
  rule becomes too coarse.
