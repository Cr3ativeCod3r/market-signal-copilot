"""Macro data port: economic time series with their publication history.

Macro numbers get revised (a jobs report, a GDP print). A provider that
keeps vintages (ALFRED) tells us not only the value but *since when* each
value was public, which is exactly what point-in-time features need.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class MacroObservation:
    """One value of a series as published in one vintage.

    ``observation_date`` is the event time (the period the value describes).
    ``vintage_date`` is the day this value was first published (ALFRED's
    ``realtime_start``). A revision is the same observation date with a later
    vintage. ``value`` is ``None`` when the provider published "no value".
    """

    series_id: str
    observation_date: date
    vintage_date: date
    value: float | None


@dataclass(frozen=True, slots=True)
class MacroFetchResult:
    source: str
    endpoint: str
    parser_version: int
    observations: list[MacroObservation]
    payload: Any
    """Raw provider records, one per observation, kept for re-parsing."""
    request_params: dict[str, Any] = field(default_factory=dict)


class MacroProvider(Protocol):
    """Fetches every vintage of a series. Raises ``ProviderError`` subclasses."""

    name: str

    async def fetch_series(self, series_id: str, start: date) -> MacroFetchResult: ...
