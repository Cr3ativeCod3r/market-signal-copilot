from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

from copilot.ml.model import design_matrix, fit_model


def synthetic(n_days: int = 300, n_symbols: int = 20, seed: int = 0) -> pd.DataFrame:
    """mom_12_1 carries the signal; everything else is noise."""
    rng = np.random.default_rng(seed)
    rows = n_days * n_symbols
    frame = pd.DataFrame(
        {
            "symbol": np.tile([f"S{i:02d}" for i in range(n_symbols)], n_days),
            "as_of_date": np.repeat(
                [date(2020, 1, 1) + timedelta(days=d) for d in range(n_days)], n_symbols
            ),
            "mom_12_1": rng.normal(0, 1, rows),
            "rsi_14": rng.uniform(0, 100, rows),
            "vix": rng.normal(20, 5, rows),
        }
    )
    frame["target"] = (frame["mom_12_1"] + rng.normal(0, 0.7, rows) > 0).astype(float)
    return frame


def test_learns_a_planted_signal() -> None:
    data = synthetic()
    train = data[data["as_of_date"] < date(2020, 9, 1)]
    test = data[data["as_of_date"] >= date(2020, 9, 1)]

    model = fit_model(train, seed=7)

    assert roc_auc_score(test["target"], model.predict_proba(test)) > 0.8


def test_same_data_and_seed_reproduce_bit_identical_predictions() -> None:
    data = synthetic()
    shuffled = data.sample(frac=1, random_state=3)

    first = fit_model(data, seed=7).predict_proba(data)
    second = fit_model(shuffled, seed=7).predict_proba(data)

    assert np.array_equal(first, second)


def test_unlabelled_rows_are_ignored_and_one_class_is_refused() -> None:
    data = synthetic(n_days=50)
    data.loc[data.index[:100], "target"] = np.nan
    fit_model(data, seed=1)  # NaN targets dropped, not treated as a class

    with pytest.raises(ValueError, match="both classes"):
        fit_model(data.assign(target=1.0), seed=1)


def test_rank_features_use_only_the_same_session() -> None:
    data = synthetic(n_days=30)
    changed = data.copy()
    later = changed["as_of_date"] > data["as_of_date"].iloc[0]
    changed.loc[later, "mom_12_1"] *= 100  # rescale every later session

    first_day = data["as_of_date"] == data["as_of_date"].iloc[0]
    before = design_matrix(data, rank_features=True)[first_day]
    after = design_matrix(changed, rank_features=True)[first_day]

    pd.testing.assert_frame_equal(before, after)
    assert before["mom_12_1"].between(0, 1).all()
    assert before["vix"].equals(data.loc[first_day, "vix"].astype(float))  # market-wide: raw


def test_rank_features_model_still_learns() -> None:
    data = synthetic()
    train = data[data["as_of_date"] < date(2020, 9, 1)]
    test = data[data["as_of_date"] >= date(2020, 9, 1)]
    model = fit_model(train, seed=7, rank_features=True)
    assert roc_auc_score(test["target"], model.predict_proba(test)) > 0.8
