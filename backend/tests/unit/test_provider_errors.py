import pytest

from copilot.ports.errors import (
    ProviderAuthError,
    ProviderDataInvalid,
    ProviderError,
    ProviderNotFound,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)


@pytest.mark.parametrize(
    ("error", "transient"),
    [
        (ProviderTimeout("tiingo", "read timeout"), True),
        (ProviderUnavailable("tiingo", "503"), True),
        (ProviderRateLimited("tiingo", "429", retry_after=30), True),
        (ProviderNotFound("tiingo", "unknown symbol"), False),
        (ProviderDataInvalid("tiingo", "bad json"), False),
        (ProviderAuthError("tiingo", "401"), False),
    ],
)
def test_errors_are_classified_as_transient_or_permanent(
    error: ProviderError, transient: bool
) -> None:
    assert error.transient is transient
    assert str(error).startswith("[tiingo]")


def test_rate_limited_carries_retry_after() -> None:
    assert ProviderRateLimited("x", "429", retry_after=12.5).retry_after == 12.5
