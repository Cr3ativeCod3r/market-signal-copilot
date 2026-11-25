from httpx import ASGITransport, AsyncClient

from copilot.api.app import create_app
from copilot.infra.settings import Settings


async def test_metrics_expose_latency_histogram_per_route() -> None:
    app = create_app(Settings(env="test", _env_file=None), readiness_checks={})  # type: ignore[call-arg]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        await client.get("/health/live")
        body = (await client.get("/metrics")).text

    assert (
        'http_request_duration_seconds_bucket{le="0.15",method="GET",route="/health/live",status="200"}'
        in body
    )
    assert "provider_requests_total" in body
