"""Inputs and results of the data quality audit."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.data_quality import Issue
from copilot.infra.tables import data_quality_issues, data_quality_runs, instruments, price_bars


@dataclass(frozen=True, slots=True)
class StoredBar:
    symbol: str
    bar_date: date
    source: str
    close: float
    adj_close: float | None
    known_at: datetime


@dataclass(frozen=True, slots=True)
class StoredRun:
    id: int
    as_of_date: date
    summary: dict[str, Any]
    checked_at: datetime
    issues: list[Issue]


class DataQualityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def bars(self, start: date, end: date) -> list[StoredBar]:
        """The newest version of every (symbol, session, source) bar in the window.

        Only instruments still in the index at ``end`` (or never in it,
        such as the benchmark ETF): a removed stock is expected to stop.
        """
        latest = (
            select(
                instruments.c.symbol,
                price_bars.c.bar_date,
                price_bars.c.source,
                price_bars.c.close,
                price_bars.c.adj_close,
                price_bars.c.known_at,
            )
            .join(instruments, instruments.c.id == price_bars.c.instrument_id)
            .where(
                price_bars.c.bar_date.between(start, end),
                or_(instruments.c.sp500_removed.is_(None), instruments.c.sp500_removed > end),
            )
            .distinct(price_bars.c.instrument_id, price_bars.c.bar_date, price_bars.c.source)
            .order_by(
                price_bars.c.instrument_id,
                price_bars.c.bar_date,
                price_bars.c.source,
                price_bars.c.known_at.desc(),
            )
        )
        rows = await self._session.execute(latest)
        return [
            StoredBar(
                r.symbol,
                r.bar_date,
                r.source,
                float(r.close),
                None if r.adj_close is None else float(r.adj_close),
                r.known_at,
            )
            for r in rows
        ]

    async def save(self, as_of: date, summary: dict[str, Any], issues: Sequence[Issue]) -> int:
        run_id: int = (
            await self._session.execute(
                data_quality_runs.insert()
                .values(as_of_date=as_of, summary=summary)
                .returning(data_quality_runs.c.id)
            )
        ).scalar_one()
        if issues:
            await self._session.execute(
                insert(data_quality_issues).on_conflict_do_nothing(),
                [
                    {
                        "run_id": run_id,
                        "check_name": i.check,
                        "symbol": i.symbol,
                        "session": i.session,
                        "detail": i.detail,
                    }
                    for i in issues
                ],
            )
        return run_id

    async def latest(self, max_issues: int) -> StoredRun | None:
        run = (
            await self._session.execute(
                select(data_quality_runs).order_by(data_quality_runs.c.id.desc()).limit(1)
            )
        ).first()
        if run is None:
            return None
        rows = await self._session.execute(
            select(data_quality_issues)
            .where(data_quality_issues.c.run_id == run.id)
            .order_by(
                data_quality_issues.c.check_name,
                data_quality_issues.c.symbol,
                data_quality_issues.c.session,
            )
            .limit(max_issues)
        )
        issues = [Issue(r.check_name, r.symbol, r.session, r.detail) for r in rows]
        return StoredRun(run.id, run.as_of_date, run.summary, run.checked_at, issues)
