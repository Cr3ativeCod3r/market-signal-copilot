"""Walk-forward splits: train on the past, test on the next block, repeat.

Each fold trains on every session up to a point (an expanding window)
and tests on the block that follows. Between them sits an embargo of at
least the label horizon: a training row at session i carries a label
that looks h sessions ahead, so without the gap the last training labels
would be computed from prices inside the test block. That overlap is a
quiet form of look-ahead, and the embargo removes it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Fold:
    train: tuple[date, ...]
    test: tuple[date, ...]


def walk_forward(
    sessions: Sequence[date],
    *,
    min_train: int,
    test_size: int,
    embargo: int,
) -> list[Fold]:
    """Expanding-window folds over ``sessions`` (sorted, unique).

    Args:
        min_train: sessions in the first training window.
        test_size: sessions per test block. The last block may be shorter.
        embargo: sessions dropped between train and test (≥ label horizon).
    """
    if min_train < 1 or test_size < 1 or embargo < 0:
        raise ValueError("min_train and test_size must be positive, embargo non-negative")
    days = sorted(set(sessions))
    folds = []
    test_start = min_train + embargo
    while test_start < len(days):
        train_end = test_start - embargo
        folds.append(
            Fold(tuple(days[:train_end]), tuple(days[test_start : test_start + test_size]))
        )
        test_start += test_size
    return folds
