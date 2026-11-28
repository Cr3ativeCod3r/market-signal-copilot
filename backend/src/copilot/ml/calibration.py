"""Probability calibration and reliability metrics.

A raw boosted-tree score is a ranking, not a probability: "0.6" rarely
means 60%. Position sizing (Kelly, M5) multiplies by this number, so it
has to mean what it says. Isotonic regression maps raw scores to
observed frequencies with a monotonic step function, fitted on sessions
the model never trained on (a later slice of the training window, after
an embargo) so it corrects real out-of-sample over-confidence.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from copilot.ml.model import FEATURE_COLUMNS, ModelConfig, SignalModel, fit_model

CALIBRATION_FRACTION = 0.2


class CalibratedModel:
    def __init__(
        self, model: SignalModel, isotonic: IsotonicRegression, calibration_ic: float = math.nan
    ) -> None:
        self.model = model
        self._isotonic = isotonic
        self.calibration_ic = calibration_ic
        """Spearman correlation of raw score and outcome on the calibration slice.

        Isotonic regression can only fit an increasing curve. When the raw
        score did not rise with the outcome there (no edge, or a reversed
        one), the fit is flat over most scores and many stocks get the same
        probability, the base rate: calibration refusing to claim an edge
        the model recently hasn't had. This number says why.
        """

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        raw = self.model.predict_proba(frame)
        return np.asarray(self._isotonic.predict(raw), dtype=float)


def fit_isotonic(raw: np.ndarray, outcome: np.ndarray) -> IsotonicRegression:
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip", increasing=True)
    iso.fit(raw, outcome)
    return iso


def fit_calibrated(
    train: pd.DataFrame,
    *,
    embargo: int,
    target: str = "target",
    config: ModelConfig | None = None,
    seed: int = 0,
    columns: Sequence[str] = FEATURE_COLUMNS,
    calibration_fraction: float = CALIBRATION_FRACTION,
    rank_features: bool = False,
) -> CalibratedModel:
    """Fit the model on the early sessions and calibrate on the last ones.

    The two slices are separated by ``embargo`` sessions, for the same
    reason as in walk-forward splits: labels look ahead.
    """
    labelled = train[train[target].notna()]
    days = sorted(labelled["as_of_date"].unique())
    cut = int(len(days) * (1 - calibration_fraction))
    if cut - embargo < 1 or cut >= len(days):
        raise ValueError("not enough sessions to fit and calibrate")
    fit_days, calib_days = set(days[: cut - embargo]), set(days[cut:])
    model = fit_model(
        labelled[labelled["as_of_date"].isin(fit_days)],
        target=target,
        config=config,
        seed=seed,
        columns=columns,
        rank_features=rank_features,
    )
    calib = labelled[labelled["as_of_date"].isin(calib_days)]
    raw = model.predict_proba(calib)
    outcome = calib[target].to_numpy(dtype=float)
    iso = fit_isotonic(raw, outcome)
    ic = float(pd.Series(raw).corr(pd.Series(outcome), method="spearman"))
    return CalibratedModel(model, iso, calibration_ic=ic)


@dataclass(frozen=True, slots=True)
class Reliability:
    brier: float
    ece: float
    """Expected calibration error: count-weighted |predicted - observed| over bins."""
    bins: pd.DataFrame
    """bin, mean_predicted, observed_rate, count (non-empty bins only)."""


def reliability(prob: np.ndarray, outcome: np.ndarray, n_bins: int = 10) -> Reliability:
    prob = np.asarray(prob, dtype=float)
    outcome = np.asarray(outcome, dtype=float)
    if len(prob) == 0:
        raise ValueError("no predictions")
    which = np.minimum((prob * n_bins).astype(int), n_bins - 1)
    frame = pd.DataFrame({"bin": which, "p": prob, "y": outcome})
    bins = (
        frame.groupby("bin")
        .agg(mean_predicted=("p", "mean"), observed_rate=("y", "mean"), count=("y", "size"))
        .reset_index()
    )
    gap = (bins["mean_predicted"] - bins["observed_rate"]).abs()
    ece = float((gap * bins["count"]).sum() / len(prob))
    brier = float(np.mean((prob - outcome) ** 2))
    return Reliability(brier, ece, bins)
