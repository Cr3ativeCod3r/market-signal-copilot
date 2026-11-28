"""Domain exception hierarchy.

Services and domain code raise these. They carry no HTTP knowledge: the
mapping to status codes lives in one place, ``copilot.api.problems``.
"""


class DomainError(Exception):
    """Base class for expected, user-facing failures."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    """A requested resource doesn't exist."""


class ConflictError(DomainError):
    """The request conflicts with current state (e.g. idempotency key reused)."""


class InvalidRequestError(DomainError):
    """Input is well-formed but semantically invalid."""


class PreconditionFailedError(DomainError):
    """An optimistic-concurrency precondition (If-Match) no longer holds."""


class PreconditionRequiredError(DomainError):
    """An update came without the If-Match header it must carry."""


class OverloadedError(DomainError):
    """The service is shedding load. The client should retry later."""

    def __init__(self, detail: str, retry_after_seconds: int) -> None:
        super().__init__(detail)
        self.retry_after_seconds = retry_after_seconds
