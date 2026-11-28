"""Write and read feature snapshots (DDIA ch. 4 column storage, ch. 11 immutable inputs).

A snapshot is two Parquet files (features, prices) plus a manifest. Its
id is a hash of the *content*, not of the bytes or the export time, so
exporting the same data twice yields the same id, and any change to the
data yields a new one. Backtests reference a snapshot id and never read
the live database. On load, the content is hashed again and compared to
the id, so a corrupted or edited snapshot is refused.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

FEATURE_KEYS = ["symbol", "as_of_date"]
PRICE_KEYS = ["symbol", "bar_date"]


class SnapshotCorrupted(Exception):
    """The files don't hash to the snapshot id they are stored under."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    snapshot_id: str
    features: pd.DataFrame
    """symbol, as_of_date, incomplete, then one float column per feature."""
    prices: pd.DataFrame
    """symbol, bar_date, close, adj_close (benchmark included)."""
    manifest: dict[str, Any]


def _canonical(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Fixed column order, row order and dtypes, whatever produced the frame."""
    values = sorted(c for c in frame.columns if c not in keys)
    out = pd.DataFrame(
        {
            keys[0]: frame[keys[0]].astype(str),
            keys[1]: pd.to_datetime(frame[keys[1]]).dt.date,
            **{c: frame[c].astype(bool if frame[c].dtype == bool else "float64") for c in values},
        }
    )
    return out.sort_values(keys, kind="mergesort").reset_index(drop=True)


def content_id(features: pd.DataFrame, prices: pd.DataFrame, feature_set_version: str) -> str:
    digest = hashlib.sha256(feature_set_version.encode())
    for frame in (features, prices):
        digest.update(json.dumps([list(frame.columns), [str(t) for t in frame.dtypes]]).encode())
        digest.update(pd.util.hash_pandas_object(frame, index=False).to_numpy().tobytes())
    return digest.hexdigest()[:16]


def write_snapshot(
    root: Path,
    features: pd.DataFrame,
    prices: pd.DataFrame,
    manifest: dict[str, Any],
) -> str:
    """Store a snapshot under ``root/<id>/`` and return its id. Idempotent."""
    features = _canonical(features, FEATURE_KEYS)
    prices = _canonical(prices, PRICE_KEYS)
    snapshot_id = content_id(features, prices, manifest["feature_set_version"])
    target = root / snapshot_id
    if (target / "manifest.json").exists():
        return snapshot_id  # immutable: same id means same content
    target.mkdir(parents=True, exist_ok=True)
    features.to_parquet(target / "features.parquet", index=False, compression="zstd")
    prices.to_parquet(target / "prices.parquet", index=False, compression="zstd")
    body = {
        **manifest,
        "snapshot_id": snapshot_id,
        "rows": {"features": len(features), "prices": len(prices)},
    }
    (target / "manifest.json").write_text(json.dumps(body, indent=2, sort_keys=True, default=str))
    return snapshot_id


def snapshot_exists(root: Path, snapshot_id: str) -> bool:
    """Cheap check before queueing work on a snapshot. Ids are hex, never paths."""
    if not snapshot_id.isalnum():
        return False
    return (root / snapshot_id / "manifest.json").is_file()


def load_snapshot(root: Path, snapshot_id: str) -> Snapshot:
    """Read a snapshot with DuckDB and verify it still hashes to its id."""
    target = root / snapshot_id
    manifest = json.loads((target / "manifest.json").read_text())
    with duckdb.connect() as con:
        features = con.execute(
            "SELECT * FROM read_parquet(?)", [str(target / "features.parquet")]
        ).df()
        prices = con.execute("SELECT * FROM read_parquet(?)", [str(target / "prices.parquet")]).df()
    features = _canonical(features, FEATURE_KEYS)
    prices = _canonical(prices, PRICE_KEYS)
    actual = content_id(features, prices, manifest["feature_set_version"])
    if actual != snapshot_id:
        raise SnapshotCorrupted(f"snapshot {snapshot_id} now hashes to {actual}")
    return Snapshot(snapshot_id, features, prices, manifest)
