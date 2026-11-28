"""Admin views. Read-only; there are no user accounts yet (see README)."""

from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from copilot.api.deps import SessionDep, SettingsDep
from copilot.domain.errors import NotFoundError
from copilot.repositories.data_quality import DataQualityRepository

router = APIRouter(prefix="/v1/admin", tags=["admin"])


class DataQualityIssue(BaseModel):
    check: Literal["missing_session", "price_jump", "source_divergence"]
    symbol: str
    session: date
    detail: dict[str, Any]


class DataQualityReport(BaseModel):
    run_id: int
    as_of_date: date
    checked_at: datetime
    summary: dict[str, Any] = Field(description="Window, symbols checked, sample, counts.")
    issues: list[DataQualityIssue] = Field(description="Capped at the API page size.")


@router.get("/data-quality", responses={404: {"description": "The audit has not run yet"}})
async def data_quality(session: SessionDep, settings: SettingsDep) -> DataQualityReport:
    """The latest data quality audit: missing sessions, suspicious jumps, source gaps."""
    run = await DataQualityRepository(session).latest(settings.api_page_size_max)
    if run is None:
        raise NotFoundError("The data quality audit has not run yet.")
    return DataQualityReport(
        run_id=run.id,
        as_of_date=run.as_of_date,
        checked_at=run.checked_at,
        summary=run.summary,
        issues=[
            DataQualityIssue(check=i.check, symbol=i.symbol, session=i.session, detail=i.detail)
            for i in run.issues
        ],
    )
