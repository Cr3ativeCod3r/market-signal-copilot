"""Response models shared by v1 routers."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from copilot.domain.freshness import Freshness


class Staleness(BaseModel):
    """How far behind the newest data is, in NYSE sessions."""

    model_config = ConfigDict(frozen=True)

    status: Literal["fresh", "delayed", "stale", "missing"]
    sessions_behind: int | None = Field(
        description="Closed sessions newer than data_as_of. Null when there is no data."
    )
    expected_session: date = Field(description="The most recent session that has closed.")

    @classmethod
    def of(cls, f: Freshness) -> "Staleness":
        return cls(status=f.status, sessions_behind=f.sessions_behind, expected_session=f.expected)
