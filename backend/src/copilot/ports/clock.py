"""Clock port: the only way code asks "what time is it?"."""

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Source of the current time. Always returns timezone-aware UTC."""

    def now(self) -> datetime: ...
