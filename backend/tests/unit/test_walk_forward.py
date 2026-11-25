from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from copilot.ml.walk_forward import walk_forward

DAYS = [date(2020, 1, 1) + timedelta(days=i) for i in range(400)]


def test_known_layout() -> None:
    folds = walk_forward(DAYS[:12], min_train=4, test_size=3, embargo=2)

    assert [(len(f.train), f.test[0], len(f.test)) for f in folds] == [
        (4, DAYS[6], 3),
        (7, DAYS[9], 3),
    ]
    assert folds[0].train[-1] == DAYS[3]  # DAYS[4..5] are the embargo


def test_invalid_arguments() -> None:
    with pytest.raises(ValueError, match="positive"):
        walk_forward(DAYS, min_train=0, test_size=5, embargo=1)


@given(
    n=st.integers(1, 400),
    min_train=st.integers(1, 100),
    test_size=st.integers(1, 60),
    embargo=st.integers(0, 20),
)
def test_folds_never_overlap_and_respect_the_embargo(
    n: int, min_train: int, test_size: int, embargo: int
) -> None:
    days = DAYS[:n]
    folds = walk_forward(days, min_train=min_train, test_size=test_size, embargo=embargo)
    index = {d: i for i, d in enumerate(days)}

    tested: list[date] = []
    for fold in folds:
        assert fold.train
        assert fold.test
        assert not set(fold.train) & set(fold.test)
        assert index[fold.test[0]] - index[fold.train[-1]] - 1 == embargo
        assert fold.train == tuple(days[: len(fold.train)])  # expanding, from the start
        tested += fold.test
    assert tested == sorted(set(tested))  # test blocks are disjoint and in order
    if folds:
        assert tested == days[min_train + embargo :]  # every later session tested once
