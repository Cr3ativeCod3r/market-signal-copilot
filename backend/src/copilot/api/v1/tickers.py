"""Instruments and daily bars, served from our database with explicit staleness."""

import math
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from copilot.api.deps import CalendarDep, ClockDep, SessionDep, SettingsDep
from copilot.api.v1.schemas import Staleness
from copilot.services.market import MarketData

router = APIRouter(prefix="/v1/tickers", tags=["tickers"])


class Ticker(BaseModel):
    symbol: str
    name: str
    exchange: str | None
    sector: str | None
    is_etf: bool
    sp500_added: date | None
    sp500_removed: date | None
    data_as_of: date | None = Field(description="Session of the newest bar we hold.")
    staleness: Staleness


class Bar(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    adj_close: float | None = Field(description="Split- and dividend-adjusted close.")
    volume: int
    source: str


class Bars(BaseModel):
    symbol: str
    bars: list[Bar]
    data_as_of: date | None
    staleness: Staleness


@router.get("/{symbol}", responses={404: {"description": "Unknown symbol"}})
async def get_ticker(
    symbol: str, session: SessionDep, clock: ClockDep, calendar: CalendarDep
) -> Ticker:
    """Reference data for one instrument, with how fresh its prices are."""
    view = await MarketData(session, clock, calendar).ticker(symbol)
    i, f = view.instrument, view.freshness
    return Ticker(
        symbol=i.symbol,
        name=i.name,
        exchange=i.exchange,
        sector=i.sector,
        is_etf=i.is_etf,
        sp500_added=i.sp500_added,
        sp500_removed=i.sp500_removed,
        data_as_of=f.data_as_of,
        staleness=Staleness.of(f),
    )


@router.get(
    "/{symbol}/bars",
    responses={404: {"description": "Unknown symbol"}, 422: {"description": "Invalid range"}},
)
async def get_bars(
    symbol: str,
    session: SessionDep,
    clock: ClockDep,
    calendar: CalendarDep,
    settings: SettingsDep,
    start: Annotated[date | None, Query(description="First session; default a year back.")] = None,
    end: Annotated[date | None, Query(description="Last session (default: today).")] = None,
) -> Bars:
    """Daily bars, one per session, as our database knows them now."""
    end = end or clock.now().date()
    start = start or end - timedelta(days=365)
    view = await MarketData(session, clock, calendar).bars(
        symbol, start, end, settings.api_max_bar_sessions
    )
    bars = [
        Bar(
            date=r["bar_date"],
            open=r["open"],
            high=r["high"],
            low=r["low"],
            close=r["close"],
            adj_close=None if math.isnan(r["adj_close"]) else r["adj_close"],
            volume=int(r["volume"]),
            source=r["source"],
        )
        for r in view.bars.to_dict("records")
    ]
    return Bars(
        symbol=view.symbol,
        bars=bars,
        data_as_of=view.freshness.data_as_of,
        staleness=Staleness.of(view.freshness),
    )
