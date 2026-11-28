import pytest

from copilot.infra.concurrency import ConcurrencyLimiter


def test_refuses_beyond_capacity_and_frees_on_release() -> None:
    limiter = ConcurrencyLimiter(2)

    first, second = limiter.try_acquire(), limiter.try_acquire()

    assert first is not None
    assert second is not None
    assert limiter.try_acquire() is None
    first.release()
    assert limiter.try_acquire() is not None


def test_double_release_frees_one_slot() -> None:
    limiter = ConcurrencyLimiter(1)
    slot = limiter.try_acquire()
    assert slot is not None

    slot.release()
    slot.release()

    assert limiter.in_use == 0


def test_capacity_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        ConcurrencyLimiter(0)
