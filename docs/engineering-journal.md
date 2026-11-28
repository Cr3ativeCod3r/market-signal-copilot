# Engineering journal

How this project changed direction, and why. Each entry: what we expected or
ran into, what we measured, what we decided. Every number links to the
script, test or report that produced it. Entries are in the order they
happened.

## 1. ONNX was supposed to make FinBERT faster. It made it slower (M2)

- **Expected:** exporting FinBERT to ONNX Runtime would speed up CPU inference.
- **Measured:** on Apple M2, PyTorch scored 69 sentences/s and ONNX Runtime 22
  ([docs/perf/finbert.md](perf/finbert.md)).
- **Decided:** PyTorch is the default runtime. The ONNX export is kept as the
  torch-free deployment option, to be measured again on the target hardware.

## 2. A strict "as known at the close" read sees no history at all (M3)

- **Ran into:** bars and news backfilled today carry today's `known_at`, so a
  feature for a 2015 session, read strictly as of the 2015 close, finds nothing.
- **Decided:** two cutoffs per feature row: event time up to the close of T, and
  one knowledge cutoff per run, stored on the row. Macro data keeps true
  publication dates (ALFRED vintages), so it stays point-in-time even in
  backfills. Limitation stated: backfilled prices show today's revisions
  ([ADR-019](adr/019-knowledge-cutoff-and-vintages.md)).

## 3. Textbook indicators made rebuilds disagree with live runs (M3)

- **Ran into:** Wilder's RSI and ATR are recursive, so a session's value depends
  on how much history was loaded, and a rebuild would flag false corrections.
- **Decided:** fixed-window variants only. A property test checks causality, and
  `copilot rebuild` reproduces 165,520 rows with an identical digest
  ([docs/perf/rebuild.md](perf/rebuild.md)).

## 4. The first backtest: the model lost to a simple rule (M4)

- **Expected:** a LightGBM classifier would beat a momentum + sentiment rule.
- **Measured** (50 large caps, 2015-2025 out of sample, after costs): LightGBM
  9.6% a year, the rule 12.1%, buy-and-hold SPY 13.4%. Calibration was good
  (ECE 0.030), but a Brier score of 0.251 meant probabilities barely left 50%
  ([docs/results/backtest.md](results/backtest.md)).
- **Checked:** the harness itself is honest. On pure noise the pipeline shows no
  skill (information ratio -1.4, the cost of trading), and a deliberately leaked
  future price gives an information ratio of 16-47
  (`backend/tests/unit/test_leakage_control.py`). A bad result was not a bug.

## 5. Picking from today's S&P 500 is look-ahead (M4)

- **Ran into:** the first universe was 50 of today's large members. In a 2015
  backtest that picks winners in advance: they're members because they grew.
- **Decided:** snapshots mark index membership per session, and the backtest
  trains and picks only among members of that day.
- **Measured limit:** of 619 former members, the free price source has history
  for 217 (729 stocks in total), so survivorship bias is reduced, not removed.

## 6. Free data has edges you only find by running it (M4)

| What happened | Measured | Decision |
|---|---|---|
| FRED refused the full vintage history | "3,981 vintage dates ... exceeds the maximum" (cap 2,000) | fetch in back-to-back windows of 1,500 and merge records a boundary cut in two |
| ALFRED had VIX values published before their own date | 32 records | `raw.quarantine` with a reason, once; never used |
| Finnhub's free tier returned nothing for 2024-2025 | 0 articles for 479 symbols; 248 for one recent week | free news covers only the trailing year, so sentiment can't be backtested on 2015-2025; collect it daily from now on |
| A backfill of 1,134 symbols crashed on one ticker | yfinance returned NaN prices, invalid in JSON | missing values stored as null and quarantined; the job resumed from its checkpoint on attempt 2, without refetching |
| Fallbacks from Finnhub to Marketaux with no visible cause | 23 fallbacks, each spending Marketaux's 100/day | buckets set below published limits, the error detail logged |
| torch and LightGBM in one process | segfault (two OpenMP runtimes) | one OpenMP thread in tests, separate processes in production |

## 7. Pivot: forecast risk, not returns (M4)

- **Reasoning:** returns over days to weeks are mostly noise, while volatility
  persists and can be forecast. Position sizing (M5) needs exactly that number,
  and calibrated probabilities, which the rule-based signal can't provide.
- **Measured** (729 stocks, 1.18M out-of-sample forecasts, 2015-2025, config
  fixed in advance on synthetic data): the model's 21-session volatility
  forecast has QLIKE 0.515 against 0.737 for trailing volatility and 0.638 for
  EWMA, and RMSE of log volatility 0.376 against 0.442 and 0.411. It is
  significantly better than the naive forecast (Diebold-Mariano t 2.1) but not
  than EWMA (t 0.6), and EWMA still wins on QLIKE in the 2015-2022 window
  ([docs/results/volatility.md](results/volatility.md)).
- **Return models, rerun** after a fix to the IC t-stat. [Run 1](results/ml-research-run1.md)
  counted overlapping 21-session labels as independent, so it overstated
  significance and picked `lgbm-ranked-21d` (t 2.5). The fix landed before the
  holdout was opened. In [run 2](results/ml-research.md) none of the six
  variants reached t > 2 (best 1.1), so the rule fixed in advance selected
  nothing and the 2023+ holdout stays unopened. The best-looking variant
  (information ratio 0.39 on 2015-2022) has an IC indistinguishable from noise.
- **Decided:** the ML in this project forecasts volatility for position sizing,
  with EWMA as fallback and benchmark; return signals stay as labeled ranking
  inputs ([ADR-020](adr/020-forecast-risk-not-returns.md)).
