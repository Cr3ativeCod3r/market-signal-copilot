"""FastAPI application factory."""

from fastapi import FastAPI

from copilot import __version__
from copilot.api import health
from copilot.api.health import ReadinessCheck
from copilot.api.problems import install_problem_handlers
from copilot.infra.logging import RequestIdMiddleware, configure_logging
from copilot.infra.settings import Settings, get_settings


def create_app(
    settings: Settings | None = None,
    readiness_checks: dict[str, ReadinessCheck] | None = None,
) -> FastAPI:
    """Build the API app. Dependencies are passed in, which keeps tests hermetic."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json=settings.env != "dev")

    app = FastAPI(
        title="Market Signal Copilot API",
        version=__version__,
        description="Signals, sizing and risk for US stocks. Not investment advice.",
    )
    app.state.settings = settings
    app.state.readiness_checks = readiness_checks or {}
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app)
    app.include_router(health.router)
    return app
