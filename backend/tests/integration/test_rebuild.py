"""Derived data is a cache: drop it, rebuild offline, get the same bytes back (DDIA ch. 1)."""

import socket
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.infra.db import create_session_factory
from copilot.infra.tables import features
from copilot.pipelines.features import FeatureInputs, build_features
from copilot.pipelines.rebuild import rebuild_derived
from tests.integration.seed import (
    MODEL,
    reset_macro,
    seed_article,
    seed_bars,
    seed_instruments,
    seed_macro,
)

CAL = NyseCalendar()
SEEDED = datetime(2025, 4, 1, tzinfo=UTC)
RANGE = (date(2025, 2, 3), date(2025, 3, 28))
INPUTS = FeatureInputs(["VIXCLS", "T10Y2Y", "DFF"], MODEL)
SYMBOLS = ["RBA", "RBB", "RBC"]


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch, migrated_url: str) -> None:
    """Fail any outbound HTTP or any socket to a host other than the test database."""
    db_host = migrated_url.split("@")[1].split(":")[0]

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("rebuild attempted a network call")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)
    monkeypatch.setattr(httpx.Client, "send", refuse)
    real_getaddrinfo = socket.getaddrinfo

    def only_db(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host not in (db_host, "localhost", "127.0.0.1"):
            raise AssertionError(f"rebuild tried to resolve {host}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", only_db)


async def test_rebuild_reproduces_identical_derived_data(
    engine: AsyncEngine, no_network: None
) -> None:
    await reset_macro(engine)
    ids = await seed_instruments(engine, SYMBOLS)
    await seed_bars(engine, ids, date(2024, 1, 2), RANGE[1], SEEDED)
    for symbol, instrument_id in ids.items():
        for i in range(5):
            published = CAL.session_close(date(2025, 3, 3 + i)) - timedelta(hours=1)
            await seed_article(engine, instrument_id, f"{symbol}-{i}", published, SEEDED, 0.1 * i)
    for series in INPUTS.macro_series:
        await seed_macro(
            engine, series, {date(2025, 1, 1) + timedelta(days=d): 1.5 for d in range(90)}, SEEDED
        )
    sessions = create_session_factory(engine)
    cutoff = datetime(2025, 4, 2, tzinfo=UTC)
    await build_features(sessions, CAL, INPUTS, SYMBOLS, *RANGE, cutoff)

    report = await rebuild_derived(sessions, CAL, INPUTS, SYMBOLS, *RANGE, cutoff)

    assert report.deleted == report.features.inserted > 0
    assert report.identical
    async with engine.connect() as conn:
        count = (
            await conn.execute(
                select(func.count()).where(
                    features.c.instrument_id.in_(ids.values()),
                    features.c.as_of_date.between(*RANGE),
                )
            )
        ).scalar_one()
    assert count == report.features.rows == len(SYMBOLS) * len(CAL.sessions(*RANGE))
