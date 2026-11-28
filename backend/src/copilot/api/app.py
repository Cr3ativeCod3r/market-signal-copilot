"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.asyncio import Redis

from copilot import __version__
from copilot.adapters.ollama import build_ollama
from copilot.api import health
from copilot.api.health import ReadinessCheck
from copilot.api.problems import install_problem_handlers
from copilot.api.v1 import admin, backtests, events, explain, signals, tickers, watchlists
from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import SystemClock
from copilot.infra.concurrency import ConcurrencyLimiter
from copilot.infra.db import create_engine, create_session_factory, database_check
from copilot.infra.logging import RequestIdMiddleware, configure_logging
from copilot.infra.metrics import MetricsMiddleware
from copilot.infra.rate_limit import redis_check
from copilot.infra.settings import Settings, get_settings
from copilot.ports.clock import Clock
from copilot.ports.llm import LLMProvider


def create_app(
    settings: Settings | None = None,
    readiness_checks: dict[str, ReadinessCheck] | None = None,
    clock: Clock | None = None,
    llm: LLMProvider | None = None,
) -> FastAPI:
    """Build the API app.

    Infrastructure (engine, sessions) is created here and stored on
    ``app.state``. Tests can pass their own readiness checks to stay
    hermetic, a fixed ``clock`` and a fake ``llm``. The engine and the LLM
    client connect lazily, so building the app never touches the network.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level, json=settings.env != "dev")
    engine = create_engine(settings)
    redis = Redis.from_url(str(settings.redis_url))
    llm = llm or build_ollama(
        settings.llm_base_url,
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
        context_tokens=settings.llm_context_tokens,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        think=settings.llm_think,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()
        await redis.aclose()
        close = getattr(llm, "aclose", None)
        if close is not None:
            await close()

    app = FastAPI(
        title="Market Signal Copilot API",
        version=__version__,
        description="Signals, sizing and risk for US stocks. Not investment advice.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = create_session_factory(engine)
    app.state.redis = redis
    app.state.clock = clock or SystemClock()
    app.state.calendar = NyseCalendar()
    app.state.llm = llm
    app.state.explain_slots = ConcurrencyLimiter(settings.explain_max_concurrency)
    app.state.readiness_checks = (
        readiness_checks
        if readiness_checks is not None
        else {"database": database_check(engine), "redis": redis_check(redis)}
    )
    app.add_middleware(MetricsMiddleware)
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app)
    app.include_router(health.router)
    app.include_router(tickers.router)
    app.include_router(signals.router)
    app.include_router(backtests.router)
    app.include_router(watchlists.router)
    app.include_router(explain.router)
    app.include_router(events.router)
    app.include_router(admin.router)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
