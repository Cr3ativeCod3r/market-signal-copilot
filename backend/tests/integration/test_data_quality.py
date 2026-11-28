from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import FixedClock
from copilot.infra.db import create_session_factory
from copilot.infra.tables import price_bars
from copilot.ports.errors import ProviderUnavailable
from copilot.ports.market_data import DailyBar, FetchResult
from copilot.services.data_quality import AuditConfig, audit
from tests.integration.seed import seed_instruments

CAL = NyseCalendar()
START, END = date(2018, 2, 1), date(2018, 3, 29)  # a quiet window no other test uses
NOW = datetime(2018, 3, 30, 12, tzinfo=UTC)  # Good Friday: the last closed session is 3-29
KNOWN = datetime(2018, 3, 30, tzinfo=UTC)


class SampleProvider:
    """Agrees with us except for one close; fails for one symbol."""

    name = "yfinance"

    async def fetch_daily(self, symbol: str, start: date, end: date) -> FetchResult:
        if symbol == "DQFAIL":
            raise ProviderUnavailable(self.name, "HTTP 503")

        def close(day: date) -> float:
            return 103.0 if (symbol, day) == ("DQOK", END) else 100.0

        bars = [
            DailyBar(symbol, d, 100, 110, 90, close(d), None, 1) for d in CAL.sessions(start, end)
        ]
        return FetchResult(self.name, "/chart", 1, bars, {})


async def seed(engine: AsyncEngine) -> None:
    ids = await seed_instruments(engine, ["DQOK", "DQGAP", "DQSPLIT", "DQFAIL"])
    days = CAL.sessions(START, END)
    rows: list[dict[str, Any]] = []
    for symbol, iid in ids.items():
        closes = np.full(len(days), 100.0)
        if symbol == "DQSPLIT":
            closes[-5:] = 50.0  # a 2:1 split the provider never adjusted
        for day, close in zip(days, closes, strict=True):
            if symbol == "DQGAP" and day == days[-3]:
                continue
            rows.append(
                {
                    "instrument_id": iid,
                    "bar_date": day,
                    "open": close,
                    "high": close * 1.1,
                    "low": close * 0.9,
                    "close": close,
                    "adj_close": close,
                    "volume": 1,
                    "source": "tiingo",
                    "known_at": KNOWN,
                }
            )
    # A second stored source that disagrees on one session.
    disputed = next(
        r for r in rows if (r["instrument_id"], r["bar_date"]) == (ids["DQFAIL"], days[-2])
    )
    rows.append({**disputed, "source": "yfinance", "close": 101.0, "adj_close": 101.0})
    async with engine.begin() as conn:
        await conn.execute(price_bars.insert(), rows)


async def test_audit_finds_injected_problems(engine: AsyncEngine, api_factory: Any) -> None:
    await seed(engine)
    sessions = create_session_factory(engine)

    report = await audit(
        sessions,
        CAL,
        FixedClock(NOW),
        SampleProvider(),
        AuditConfig(window_sessions=20, sample_size=10),
    )

    app = api_factory(NOW)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        response = await c.get("/v1/admin/data-quality")
    assert response.status_code == 200
    body = response.json()
    assert body["run_id"] == report.run_id
    mine = {
        (i["check"], i["symbol"], i["session"])
        for i in body["issues"]
        if i["symbol"].startswith("DQ")
    }
    days = CAL.sessions(START, END)
    first_in_window = days[-20]
    assert (
        mine
        == {
            ("missing_session", "DQGAP", days[-3].isoformat()),
            ("price_jump", "DQSPLIT", days[-5].isoformat()),
            ("source_divergence", "DQFAIL", days[-2].isoformat()),  # two stored sources
            ("source_divergence", "DQOK", END.isoformat()),  # caught by the re-fetched sample
        }
        | {  # the second provider never saw the split: the sample flags it too
            ("source_divergence", "DQSPLIT", d.isoformat()) for d in days[-5:]
        }
    )
    assert body["summary"]["sample_failures"] == 1
    assert body["summary"]["window"] == [first_in_window.isoformat(), END.isoformat()]
