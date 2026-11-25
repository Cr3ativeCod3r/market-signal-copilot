"""Synthetic snapshots with a planted, known signal (no database, no network)."""

from pathlib import Path

import numpy as np
import pandas as pd

from copilot.snapshots.store import Snapshot, load_snapshot, write_snapshot

BENCHMARK = "SPY"


def synthetic_frames(
    n_days: int = 700, n_symbols: int = 15, strength: float = 0.004, seed: int = 0
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Features and prices where ``mom_12_1`` at T predicts the return T -> T+1.

    ``strength`` is the daily return per unit of signal. 0 means pure noise.
    """
    rng = np.random.default_rng(seed)
    days = [d.date() for d in pd.bdate_range("2020-01-01", periods=n_days)]
    symbols = [f"S{i:02d}" for i in range(n_symbols)]
    signal = rng.normal(0, 1, (n_days, n_symbols))
    market = rng.normal(0.0003, 0.01, n_days)
    noise = rng.normal(0, 0.015, (n_days, n_symbols))
    returns = np.zeros((n_days, n_symbols))
    returns[1:] = market[1:, None] + strength * signal[:-1] + noise[1:]
    closes = 100 * np.cumprod(1 + returns, axis=0)
    bench = 400 * np.cumprod(1 + np.r_[0.0, market[1:]])

    features = pd.DataFrame(
        {
            "symbol": np.tile(symbols, n_days),
            "as_of_date": np.repeat(days, n_symbols),
            "incomplete": False,
            "mom_12_1": signal.ravel(),
            "rsi_14": rng.uniform(20, 80, n_days * n_symbols),
            "sentiment": rng.normal(0, 0.3, n_days * n_symbols),
            "ma_cross_50_200": 0.01,
            "vix": np.repeat(rng.normal(20, 3, n_days), n_symbols),
        }
    )
    prices = pd.DataFrame(
        {
            "symbol": np.tile([*symbols, BENCHMARK], n_days),
            "bar_date": np.repeat(days, n_symbols + 1),
            "close": np.c_[closes, bench].ravel(),
        }
    )
    prices["adj_close"] = prices["close"]
    return features, prices


def synthetic_snapshot(root: Path, **kwargs: float) -> Snapshot:
    features, prices = synthetic_frames(**kwargs)  # type: ignore[arg-type]
    manifest = {"feature_set_version": "v1", "benchmark": BENCHMARK}
    return load_snapshot(root, write_snapshot(root, features, prices, manifest))
