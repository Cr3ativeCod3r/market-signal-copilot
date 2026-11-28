"""Request-scoped dependencies. Everything comes from ``app.state``, built once in create_app."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.infra.settings import Settings
from copilot.ports.clock import Clock


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def get_calendar(request: Request) -> NyseCalendar:
    calendar: NyseCalendar = request.app.state.calendar
    return calendar


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SessionDep = Annotated[AsyncSession, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]
CalendarDep = Annotated[NyseCalendar, Depends(get_calendar)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
