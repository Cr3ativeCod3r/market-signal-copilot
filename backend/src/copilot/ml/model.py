"""LightGBM signal model: probability that a stock beats the benchmark.

Determinism matters more than the last basis point of accuracy here: a
backtest must be reproducible bit for bit (DDIA ch. 11). So training is
single-threaded with LightGBM's deterministic mode, a fixed seed, and
rows in a canonical order. Hyperparameters are deliberately small and
conservative (shallow trees, many samples per leaf): daily equity
returns are mostly noise, and a flexible model mostly learns the noise.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd

FEATURE_COLUMNS: tuple[str, ...] = (
    "ret_1d",
    "ret_5d",
    "ret_21d",
    "mom_12_1",
    "rsi_14",
    "atr_14_pct",
    "ma_cross_50_200",
    "vol_21d",
    "sentiment",
    "news_count",
    "vix",
    "term_spread",
    "curve_inverted",
    "fed_funds_change_3m",
)
MODEL_VERSION = "lgbm@1"


@dataclass(frozen=True, slots=True)
class ModelConfig:
    n_estimators: int = 150
    learning_rate: float = 0.03
    num_leaves: int = 7
    min_child_samples: int = 200
    colsample_bytree: float = 0.8
    reg_lambda: float = 1.0


class SignalModel:
    """A fitted classifier over ``FEATURE_COLUMNS`` (missing columns read as NaN)."""

    def __init__(self, booster: lgb.LGBMClassifier, columns: Sequence[str]) -> None:
        self._booster = booster
        self.columns = tuple(columns)

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        """P(target = 1) per row."""
        raw = self._booster.predict_proba(design_matrix(frame, self.columns))
        return np.asarray(raw, dtype=float)[:, 1]


def design_matrix(frame: pd.DataFrame, columns: Sequence[str] = FEATURE_COLUMNS) -> pd.DataFrame:
    return frame.reindex(columns=list(columns)).astype(float)


def fit_model(
    train: pd.DataFrame,
    *,
    target: str = "target",
    config: ModelConfig | None = None,
    seed: int = 0,
    columns: Sequence[str] = FEATURE_COLUMNS,
) -> SignalModel:
    """Fit on rows with a known target. Same data, config and seed → same model.

    ``train`` needs symbol and as_of_date columns, which fix the row order.
    """
    config = config or ModelConfig()
    rows = train[train[target].notna()].sort_values(["as_of_date", "symbol"], kind="mergesort")
    if rows[target].nunique() < 2:
        raise ValueError("training data needs both classes")
    booster = lgb.LGBMClassifier(
        **asdict(config),
        random_state=seed,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,
        verbose=-1,
    )
    booster.fit(design_matrix(rows, columns), rows[target].astype(int))
    return SignalModel(booster, columns)
