"""The signals screen: one session's signals with risk and size, paged by cursor."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from copilot.api.deps import CalendarDep, ClockDep, SessionDep, SettingsDep
from copilot.api.v1.schemas import Staleness
from copilot.services.signals import list_signals

router = APIRouter(prefix="/v1/signals", tags=["signals"])


class Risk(BaseModel):
    weight: float | None = Field(
        description="Suggested fraction of capital after all limits. 0 unless the signal is long."
    )
    vol_forecast: float | None = Field(description="Annualized volatility forecast.")
    vol_source: Literal["model", "ewma"] | None
    var_confidence: float | None
    var: float | None = Field(description="One-day historical VaR as a loss fraction.")
    cvar: float | None = Field(description="Mean loss on days beyond VaR.")
    stop_price: float | None = Field(description="ATR stop for a long position.")
    stop_distance: float | None
    drawdown_at_stop: float | None = Field(
        description="Share of the portfolio lost if stopped out; gaps can make it worse."
    )


class Signal(BaseModel):
    symbol: str
    name: str
    sector: str | None
    direction: Literal["long", "neutral", "avoid"]
    score: float
    prob: float | None = Field(description="Calibrated probability of beating SPY, if any.")
    incomplete: bool = Field(description="Some inputs (prices, news, macro) were missing.")
    last_close: float | None
    last_bar_date: date | None
    risk: Risk
    computed_at: datetime


class SignalList(BaseModel):
    as_of_date: date
    model_version: str
    items: list[Signal]
    next_cursor: str | None = Field(description="Pass as `cursor` for the next page.")
    data_as_of: date
    staleness: Staleness
    disclaimer: str = "Educational and research use only. Not investment advice."


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _signal(r: dict[str, Any]) -> Signal:
    return Signal(
        symbol=r["symbol"],
        name=r["name"],
        sector=r["sector"],
        direction=r["direction"],
        score=r["score"],
        prob=r["prob"],
        incomplete=r["incomplete"],
        last_close=_float(r["last_close"]),
        last_bar_date=r["last_bar_date"],
        risk=Risk(**{k: r[k] for k in Risk.model_fields}),
        computed_at=r["computed_at"],
    )


@router.get(
    "",
    responses={
        404: {"description": "No signals for the model"},
        422: {"description": "Malformed cursor or invalid query"},
    },
)
async def get_signals(
    session: SessionDep,
    clock: ClockDep,
    calendar: CalendarDep,
    settings: SettingsDep,
    model: Annotated[str, Query(description="Model version, e.g. lgbm@1.")] = "baseline@1",
    as_of: Annotated[date | None, Query(description="Session; default the newest.")] = None,
    direction: Annotated[Literal["long", "neutral", "avoid"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1)] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> SignalList:
    """Signals of one session, best score first, with risk and suggested size."""
    page = await list_signals(
        session,
        clock,
        calendar,
        model_version=model,
        limit=min(limit, settings.api_page_size_max),
        as_of_date=as_of,
        direction=direction,
        cursor=cursor,
    )
    return SignalList(
        as_of_date=page.as_of_date,
        model_version=page.model_version,
        items=[_signal(r) for r in page.rows],
        next_cursor=page.next_cursor,
        data_as_of=page.as_of_date,
        staleness=Staleness.of(page.freshness),
    )
