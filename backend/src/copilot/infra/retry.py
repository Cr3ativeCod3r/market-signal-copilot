"""Retry policy for provider calls (DDIA ch. 2: avoid retry storms).

- Only *transient* errors are retried. Permanent ones fail immediately.
- Waits grow exponentially with full jitter, so many clients that failed
  together don't retry together.
- A server-provided ``Retry-After`` wins over the computed backoff, but is
  capped. A wait beyond the cap means "give up now and let the fallback or
  the next scheduled run handle it".
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from copilot.ports.errors import ProviderError, ProviderRateLimited


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 4
    base_seconds: float = 0.5
    max_backoff_seconds: float = 30.0
    max_retry_after_seconds: float = 60.0


async def with_retry[T](
    call: Callable[[], Awaitable[T]],
    policy: RetryPolicy | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run ``call`` and retry transient provider errors per ``policy``."""
    policy = policy or RetryPolicy()
    jitter = wait_random_exponential(multiplier=policy.base_seconds, max=policy.max_backoff_seconds)

    def wait(state: RetryCallState) -> float:
        exc = state.outcome.exception() if state.outcome else None
        if isinstance(exc, ProviderRateLimited) and exc.retry_after is not None:
            return min(exc.retry_after, policy.max_retry_after_seconds)
        return float(jitter(state))

    def retryable(exc: BaseException) -> bool:
        if isinstance(exc, ProviderRateLimited) and exc.retry_after is not None:
            return exc.retry_after <= policy.max_retry_after_seconds
        return isinstance(exc, ProviderError) and exc.transient

    retrying = AsyncRetrying(
        stop=stop_after_attempt(policy.max_attempts),
        wait=wait,
        retry=retry_if_exception(retryable),
        sleep=sleep,
        reraise=True,
    )
    async for attempt in retrying:
        with attempt:
            return await call()
    raise AssertionError("unreachable")  # pragma: no cover
