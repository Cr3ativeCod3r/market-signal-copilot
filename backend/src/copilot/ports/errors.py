"""Typed failures of external providers (DDIA ch. 5 and 9).

A network call isn't a function call: it can time out with an unknown
outcome, be rate-limited, or return garbage. Adapters translate every
failure into one of these types so callers decide on *category*
(retry or not) instead of parsing HTTP details.
"""


class ProviderError(Exception):
    """Base class. ``provider`` names the adapter that failed."""

    transient: bool = False

    def __init__(self, provider: str, detail: str) -> None:
        super().__init__(f"[{provider}] {detail}")
        self.provider = provider
        self.detail = detail


class TransientProviderError(ProviderError):
    """Retrying later may succeed."""

    transient = True


class ProviderTimeout(TransientProviderError):
    """No response in time. The outcome is unknown, so only retry idempotent reads."""


class ProviderUnavailable(TransientProviderError):
    """5xx, connection refused, DNS failure, or an open circuit breaker."""


class ProviderRateLimited(TransientProviderError):
    """429 or a local rate-limit budget exhausted."""

    def __init__(self, provider: str, detail: str, retry_after: float | None = None) -> None:
        super().__init__(provider, detail)
        self.retry_after = retry_after


class PermanentProviderError(ProviderError):
    """Retrying the same request won't help."""


class ProviderNotFound(PermanentProviderError):
    """Unknown symbol or empty history."""


class ProviderDataInvalid(PermanentProviderError):
    """The response doesn't match the expected format."""


class ProviderAuthError(PermanentProviderError):
    """Missing or rejected API key."""
