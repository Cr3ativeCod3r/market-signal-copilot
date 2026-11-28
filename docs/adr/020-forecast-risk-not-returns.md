# ADR-020: Forecast risk, not returns

- Status: accepted
- Date: 2026-11-28
- DDIA reference: ch. 14 "Doing the Right Thing", p. 586–588 (accountability
  for predictions that drive decisions); ch. 13 "Trust, but Verify", p. 571–579

## Context

M4 set out to predict which S&P 500 stocks beat SPY over the next 5 sessions.
The first walk-forward backtest (50 large caps, 2015–2025, after costs) had
LightGBM at 9.6% a year, the momentum rule at 12.1% and buy-and-hold SPY at
13.4% ([backtest.md](../results/backtest.md)). Calibration was good (ECE
0.030), but a Brier score of 0.251 meant the probabilities barely moved away
from 50%. A leakage control test showed the harness itself is sound
(`test_leakage_control.py`), so the bad result was not a bug.

After fixing look-ahead in the universe (point-in-time index membership,
729 stocks), the return models were compared under a selection protocol fixed
in advance: development window up to 2022-12-31, every variant recorded,
holdout opened once, and only for a selected variant
([ml-research.md](../results/ml-research.md)).
Six variants were tried. None reached a rank IC t-stat above 2 (the best was
1.1), so no return model was selected and the holdout was never opened. The
highest development information ratio, 0.39 (`lgbm-ranked-21d`), comes with
an IC that is indistinguishable from noise. A first run had picked that
variant because its t-stat counted overlapping 21-session labels as
independent; the metric was fixed before the holdout was opened
([run 1](../results/ml-research-run1.md)).

Volatility behaves differently. It persists, so it can be forecast, and it
is exactly the input position sizing (M5) needs. On 1.18M out-of-sample
forecasts the LightGBM volatility model had QLIKE 0.515, against 0.737 for
trailing volatility and 0.638 for EWMA ([volatility.md](../results/volatility.md)).

## Decision

- **The ML in this project forecasts risk.** `ml/volatility.py`
  (`lgbm-vol@1`) produces a 21-session volatility forecast per stock, and M5
  volatility targeting divides the risk budget by it.
- **EWMA stays next to it.** The model beats trailing volatility
  significantly (Diebold-Mariano t 2.1) but not EWMA (t 0.6), and EWMA wins on
  QLIKE in the development window. So EWMA is the fallback when a model
  forecast is missing, and every volatility report shows both.
- **Return signals stay, labeled for what they are.** The rule-based signal
  and the calibrated LightGBM probability remain as ranking inputs and as
  inputs to capped Kelly sizing. The README and UI state that they do not beat
  SPY after costs in our tests.
- **Research protocol is part of the code.** Model selection runs only through
  `scripts/research_ml.py`: fixed rule, every trial written down, holdout once.
  The return holdout (2023 onwards) is still unopened and reserved for a
  variant that first passes the rule on the development window.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Keep tuning the return model until it beats SPY | a nicer headline number | each extra trial raises the odds of a false discovery; the holdout loses meaning | we would be fitting noise and reporting it as skill |
| Drop ML, keep only the rule | simplest | gives up the one forecast that measurably works | volatility forecasting beats both baselines out of sample |
| EWMA only for volatility | no model to maintain, statistically tied with the model | worse on RMSE in every window and on QLIKE overall and in the holdout | kept as fallback and benchmark, not as the default |
| Bigger models, more features, intraday data | might find signal | data we don't have for free; months of work | out of scope for a free-data, single-node project |

## Consequences

- The project's claim changes from "predicts winners" to "sizes positions by
  forecast risk, with honest return signals". This is more defensible and
  matches what the evidence supports.
- M5 step 5.02 uses the model forecast with EWMA fallback; 5.03 (Kelly) uses
  the calibrated probability, capped, knowing its edge is small.
- We must monitor the volatility model against EWMA. A model that is only
  tied with a 30-line formula has to keep earning its place.

## Evidence

- `docs/results/ml-research.md`: all six return-model variants on the
  development window, none selected (`scripts/research_ml.py`); run 1, with the overstated t-stat, kept in
  `docs/results/ml-research-run1.md`
- `docs/results/volatility.md`: model vs naive vs EWMA, all windows
  (`scripts/eval_volatility.py`)
- `backend/tests/unit/test_volatility_model.py`, `test_leakage_control.py`,
  `test_backtest_run.py` (IC t-stat on non-overlapping sessions)
- `docs/engineering-journal.md`, entries 4, 5 and 7

## Revisit when

- A return variant passes the selection rule (rank IC t > 2 on non-overlapping
  sessions) **and** then has a positive information ratio on the unopened 2023+
  holdout.
- The volatility model's QLIKE is worse than EWMA's over a rolling 12-month
  window: switch the default to EWMA.
