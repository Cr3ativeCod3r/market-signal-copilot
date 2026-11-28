"""Prometheus metrics (DDIA ch. 2: measure percentiles, not averages).

Latencies are histograms so p95/p99 can be computed. Durations use
``time.perf_counter()``, a monotonic clock that NTP can't move.
"""

import time

from prometheus_client import Counter, Gauge, Histogram
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.15, 0.25, 0.4, 0.75, 1.0, 2.5, 5.0, 10.0)

HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "API request latency",
    ["method", "route", "status"],
    buckets=_LATENCY_BUCKETS,
)
PROVIDER_REQUESTS = Counter(
    "provider_requests_total", "Calls to external data providers", ["provider", "outcome"]
)
PROVIDER_LATENCY = Histogram(
    "provider_request_duration_seconds",
    "External provider call latency",
    ["provider"],
    buckets=_LATENCY_BUCKETS,
)
CIRCUIT_OPEN = Gauge("circuit_open", "1 if the provider's circuit is open", ["provider"])


class MetricsMiddleware:
    """Pure ASGI middleware recording latency per route template (low cardinality)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status = 500

        async def capture(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            route = scope.get("route")
            template = getattr(route, "path", "unmatched")
            HTTP_LATENCY.labels(scope["method"], template, str(status)).observe(
                time.perf_counter() - start
            )


EXPLAIN_TTFT = Histogram(
    "explain_time_to_first_token_seconds",
    "Time from an /explain request to the first answer token (SLO: p95 < 2 s)",
    buckets=(0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0, 20.0, 40.0, 60.0),
)
EXPLAIN_OUTCOMES = Counter(
    "explain_outcomes_total",
    "Finished /explain requests: completed (grounded or not), failed, shed",
    ["outcome"],
)
EXPLAIN_IN_FLIGHT = Gauge("explain_in_flight", "Explanations being generated now")
DATA_QUALITY_ISSUES = Counter(
    "data_quality_issues_total", "Findings of the nightly data quality audit", ["check"]
)
