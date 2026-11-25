from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from copilot.snapshots.store import SnapshotCorrupted, load_snapshot, write_snapshot

MANIFEST = {"feature_set_version": "v1"}


def frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    features = pd.DataFrame(
        {
            "symbol": ["MSFT", "AAPL", "AAPL"],
            "as_of_date": [date(2025, 1, 3), date(2025, 1, 3), date(2025, 1, 2)],
            "incomplete": [False, False, True],
            "rsi_14": [55.0, 40.0, None],
            "vix": [17.0, 17.0, 18.0],
        }
    )
    prices = pd.DataFrame(
        {
            "symbol": ["SPY", "AAPL"],
            "bar_date": [date(2025, 1, 2), date(2025, 1, 2)],
            "close": [590.0, 240.0],
            "adj_close": [588.0, 239.5],
        }
    )
    return features, prices


def test_same_content_gives_the_same_id_whatever_the_order(tmp_path: Path) -> None:
    features, prices = frames()
    shuffled = features.iloc[[2, 0, 1]][["vix", "rsi_14", "incomplete", "as_of_date", "symbol"]]

    first = write_snapshot(tmp_path, features, prices, MANIFEST)
    second = write_snapshot(tmp_path / "other", shuffled, prices.iloc[::-1], MANIFEST)

    assert first == second
    assert len(first) == 16


def test_any_change_gives_a_new_id(tmp_path: Path) -> None:
    features, prices = frames()
    changed = features.copy()
    changed.loc[0, "rsi_14"] = 55.000001

    assert write_snapshot(tmp_path, features, prices, MANIFEST) != write_snapshot(
        tmp_path, changed, prices, MANIFEST
    )
    assert write_snapshot(tmp_path, features, prices, MANIFEST) != write_snapshot(
        tmp_path, features, prices, {"feature_set_version": "v2"}
    )


def test_roundtrip_through_parquet_and_duckdb(tmp_path: Path) -> None:
    features, prices = frames()
    snapshot_id = write_snapshot(tmp_path, features, prices, MANIFEST)

    snapshot = load_snapshot(tmp_path, snapshot_id)

    assert snapshot.manifest["rows"] == {"features": 3, "prices": 2}
    assert snapshot.features["symbol"].tolist() == ["AAPL", "AAPL", "MSFT"]
    assert snapshot.features["as_of_date"].iloc[0] == date(2025, 1, 2)
    assert pd.isna(snapshot.features["rsi_14"].iloc[0])


def test_edited_snapshot_is_refused(tmp_path: Path) -> None:
    features, prices = frames()
    snapshot_id = write_snapshot(tmp_path, features, prices, MANIFEST)
    tampered = features.assign(vix=99.0)
    tampered.to_parquet(tmp_path / snapshot_id / "features.parquet", index=False)

    with pytest.raises(SnapshotCorrupted):
        load_snapshot(tmp_path, snapshot_id)
