"""Volatility forecasting: how much will a stock move over the next month?

Unlike returns, volatility is persistent (a calm stock tends to stay
calm, a turbulent one stays turbulent), so it can be forecast with
real skill. Position sizing needs exactly this number: volatility
targeting divides a risk budget by expected volatility.

A forecast only counts if it beats the simple alternatives, so every
evaluation compares three forecasters on the same out-of-sample rows:
- ``naive``: the trailing 21-session realized volatility;
- ``ewma``: an exponentially weighted volatility (RiskMetrics, lambda 0.94),
  truncated to a fixed 63-session window so it stays deterministic;
- ``model``: LightGBM on log volatility using both baselines plus range,
  beta, liquidity and market-regime features, so it can only add to them.

Losses are QLIKE (the standard, robust loss for comparing variance
forecasts) and RMSE of log volatility. A Diebold-Mariano style t-stat on
per-session mean loss differences says whether an improvement is more
than noise.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd

from copilot.ml.walk_forward import walk_forward

VOL_FEATURES: tuple[str, ...] = (
    "vol_21d",
    "ewma_vol",
    "atr_14_pct",
    "idio_vol_63",
    "beta_63",
    "ret_5d",
    "ret_21d",
    "high_52w_dist",
    "amihud_21",
    "volume_ratio_21_63",
    "vix",
    "term_spread",
)
MODEL_VERSION = "lgbm-vol@1"
EWMA_LAMBDA = 0.94
EWMA_WINDOW = 63
FLOOR = 0.01
"""Volatilities are floored at 1% a year so logs and ratios stay finite."""


@dataclass(frozen=True, slots=True)
class VolModelConfig:
    n_estimators: int = 200
    learning_rate: float = 0.05
    num_leaves: int = 15
    min_child_samples: int = 200
    colsample_bytree: float = 0.8
    reg_lambda: float = 1.0


def ewma_volatility(closes: pd.DataFrame) -> pd.DataFrame:
    """Annualized EWMA volatility per column, weights truncated to ``EWMA_WINDOW`` sessions."""
    squared = (closes / closes.shift(1)).apply(np.log) ** 2
    weights = EWMA_LAMBDA ** np.arange(EWMA_WINDOW)  # lag 0 = today, the heaviest
    weights = weights / weights.sum()
    variance = sum(
        (weight * squared.shift(lag) for lag, weight in enumerate(weights)),
        start=pd.DataFrame(0.0, index=closes.index, columns=closes.columns),
    )  # a NaN anywhere in the window makes the session NaN, as with a rolling window
    result: pd.DataFrame = variance.pow(0.5) * np.sqrt(252)
    return result


def qlike(forecast: np.ndarray, realized: np.ndarray) -> np.ndarray:
    """QLIKE loss on variances: r/f - log(r/f) - 1. Zero for a perfect forecast."""
    ratio = (np.maximum(realized, FLOOR) / np.maximum(forecast, FLOOR)) ** 2
    out: np.ndarray = ratio - np.log(ratio) - 1
    return out


class VolatilityModel:
    def __init__(self, booster: lgb.LGBMRegressor, columns: Sequence[str]) -> None:
        self._booster = booster
        self.columns = tuple(columns)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        """Forecast annualized volatility for each row."""
        matrix = frame.reindex(columns=list(self.columns)).astype(float)
        out: np.ndarray = np.exp(np.asarray(self._booster.predict(matrix), dtype=float))
        return out


def fit_volatility_model(
    train: pd.DataFrame,
    *,
    target: str = "fwd_vol",
    config: VolModelConfig | None = None,
    seed: int = 0,
    columns: Sequence[str] = VOL_FEATURES,
) -> VolatilityModel:
    """Fit on log volatility. Deterministic: one thread, fixed seed, canonical row order."""
    config = config or VolModelConfig()
    rows = train[train[target].notna()].sort_values(["as_of_date", "symbol"], kind="mergesort")
    if rows.empty:
        raise ValueError("no labelled rows to train on")
    booster = lgb.LGBMRegressor(
        **asdict(config),
        random_state=seed,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,
        verbose=-1,
    )
    matrix = rows.reindex(columns=list(columns)).astype(float)
    booster.fit(matrix, np.log(np.maximum(rows[target].to_numpy(dtype=float), FLOOR)))
    return VolatilityModel(booster, columns)


@dataclass(frozen=True, slots=True)
class ForecastScore:
    qlike: float
    rmse_log: float


@dataclass(frozen=True, slots=True)
class VolatilityEvaluation:
    rows: int
    sessions: int
    folds: int
    scores: dict[str, ForecastScore]
    """Per forecaster: naive, ewma, model."""
    dm_t: dict[str, float]
    """t-stat of the per-session QLIKE difference (baseline - model) on sessions
    ``horizon`` apart, so overlapping labels don't inflate it. > 2 means the
    model is significantly better than that baseline."""
    predictions: pd.DataFrame

    def summary(self) -> dict[str, object]:
        return {
            "rows": self.rows,
            "sessions": self.sessions,
            "folds": self.folds,
            "scores": {k: asdict(v) for k, v in self.scores.items()},
            "dm_t": self.dm_t,
        }


def _dm_t(loss_baseline: pd.Series, loss_model: pd.Series, step: int) -> float:
    diff = (loss_baseline - loss_model).sort_index().iloc[::step]
    if len(diff) < 2 or diff.std(ddof=1) == 0:
        return 0.0
    return round(float(diff.mean() / diff.std(ddof=1) * np.sqrt(len(diff))), 3)


def evaluate_volatility(
    data: pd.DataFrame,
    *,
    min_train_sessions: int = 504,
    test_size: int = 63,
    horizon: int = 21,
    config: VolModelConfig | None = None,
    seed: int = 0,
) -> VolatilityEvaluation:
    """Walk-forward evaluation of the model against the naive and EWMA forecasts.

    ``data`` has symbol, as_of_date, the feature columns, ``ewma_vol`` and
    ``fwd_vol`` (the label). The embargo equals the horizon, because a label
    looks ``horizon`` sessions ahead.
    """
    sessions = sorted(data["as_of_date"].unique())
    folds = walk_forward(
        sessions, min_train=min_train_sessions, test_size=test_size, embargo=horizon
    )
    if not folds:
        raise ValueError("not enough sessions for one fold")
    parts = []
    for fold in folds:
        train = data[data["as_of_date"].isin(fold.train)]
        test = data[data["as_of_date"].isin(fold.test)].dropna(subset=["fwd_vol", "vol_21d"])
        model = fit_volatility_model(train, config=config, seed=seed)
        scored = test[["symbol", "as_of_date", "fwd_vol", "vol_21d", "ewma_vol"]].copy()
        scored["model"] = model.predict(test)
        parts.append(scored)
    out = pd.concat(parts, ignore_index=True).rename(
        columns={"vol_21d": "naive", "ewma_vol": "ewma"}
    )
    out["ewma"] = out["ewma"].fillna(out["naive"])
    realized = out["fwd_vol"].to_numpy(dtype=float)

    scores: dict[str, ForecastScore] = {}
    per_session: dict[str, pd.Series] = {}
    for name in ("naive", "ewma", "model"):
        forecast = out[name].to_numpy(dtype=float)
        loss = qlike(forecast, realized)
        log_error = np.log(np.maximum(forecast, FLOOR)) - np.log(np.maximum(realized, FLOOR))
        scores[name] = ForecastScore(
            qlike=round(float(loss.mean()), 6),
            rmse_log=round(float(np.sqrt(np.mean(log_error**2))), 6),
        )
        per_session[name] = pd.Series(loss).groupby(out["as_of_date"].to_numpy()).mean()
    return VolatilityEvaluation(
        rows=len(out),
        sessions=out["as_of_date"].nunique(),
        folds=len(folds),
        scores=scores,
        dm_t={b: _dm_t(per_session[b], per_session["model"], horizon) for b in ("naive", "ewma")},
        predictions=out,
    )
