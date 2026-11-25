import pytest

from copilot.infra.retry import RetryPolicy, with_retry
from copilot.ports.errors import (
    ProviderDataInvalid,
    ProviderError,
    ProviderRateLimited,
    ProviderTimeout,
)


class Flaky:
    def __init__(self, *errors: ProviderError) -> None:
        self.errors = list(errors)
        self.calls = 0

    async def __call__(self) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


class Sleeps:
    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


async def test_retries_transient_errors_then_succeeds() -> None:
    call, sleep = Flaky(ProviderTimeout("p", "t"), ProviderTimeout("p", "t")), Sleeps()

    assert await with_retry(call, sleep=sleep) == "ok"
    assert call.calls == 3
    assert len(sleep.waits) == 2
    assert all(0 <= w <= RetryPolicy().max_backoff_seconds for w in sleep.waits)


async def test_permanent_errors_are_not_retried() -> None:
    call, sleep = Flaky(ProviderDataInvalid("p", "bad")), Sleeps()

    with pytest.raises(ProviderDataInvalid):
        await with_retry(call, sleep=sleep)
    assert call.calls == 1


async def test_gives_up_after_max_attempts() -> None:
    call = Flaky(*[ProviderTimeout("p", "t") for _ in range(10)])

    with pytest.raises(ProviderTimeout):
        await with_retry(call, RetryPolicy(max_attempts=3), sleep=Sleeps())
    assert call.calls == 3


async def test_honours_short_retry_after() -> None:
    call, sleep = Flaky(ProviderRateLimited("p", "429", retry_after=7)), Sleeps()

    await with_retry(call, sleep=sleep)
    assert sleep.waits == [7]


async def test_long_retry_after_fails_fast() -> None:
    # An hour-long wait is better handled by the fallback provider.
    call = Flaky(ProviderRateLimited("p", "429", retry_after=3600))

    with pytest.raises(ProviderRateLimited):
        await with_retry(call, sleep=Sleeps())
    assert call.calls == 1
