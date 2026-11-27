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
    "ret_63d",
    "high_52w_dist",
    "volume_ratio_21_63",
    "amihud_21",
    "beta_63",
    "idio_vol_63",
    "sentiment",
    "news_count",
    "vix",
    "term_spread",
    "curve_inverted",
    "fed_funds_change_3m",
)
MODEL_VERSION = "lgbm@1"
MARKET_WIDE: frozenset[str] = frozenset(
    {"vix", "term_spread", "curve_inverted", "fed_funds_change_3m"}
)
"""Same value for every stock on a session: never ranked across stocks."""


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

    def __init__(
        self, booster: lgb.LGBMClassifier, columns: Sequence[str], rank_features: bool = False
    ) -> None:
        self._booster = booster
        self.columns = tuple(columns)
        self.rank_features = rank_features

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        """P(target = 1) per row."""
        raw = self._booster.predict_proba(design_matrix(frame, self.columns, self.rank_features))
        return np.asarray(raw, dtype=float)[:, 1]


def design_matrix(
    frame: pd.DataFrame, columns: Sequence[str] = FEATURE_COLUMNS, rank_features: bool = False
) -> pd.DataFrame:
    """Model inputs. With ``rank_features``, stock-specific columns become per-session
    percentile ranks in (0, 1].

    Ranking within a session uses only that session's cross-section, so it adds
    no look-ahead. It removes level shifts over time (a 20% momentum means
    something different in 2017 and 2020) that trees otherwise split on.
    """
    matrix = frame.reindex(columns=list(columns)).astype(float)
    if rank_features:
        stock_specific = [c for c in matrix.columns if c not in MARKET_WIDE]
        sessions = frame["as_of_date"]
        matrix[stock_specific] = matrix[stock_specific].groupby(sessions).rank(pct=True)
    return matrix


def fit_model(
    train: pd.DataFrame,
    *,
    target: str = "target",
    config: ModelConfig | None = None,
    seed: int = 0,
    columns: Sequence[str] = FEATURE_COLUMNS,
    rank_features: bool = False,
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
    booster.fit(design_matrix(rows, columns, rank_features), rows[target].astype(int))
    return SignalModel(booster, columns, rank_features)
