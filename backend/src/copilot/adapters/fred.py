"""FRED / ALFRED macro series with full vintage history.

Docs: https://fred.stlouisfed.org/docs/api/fred/series_observations.html
Asking for the real-time period 1776-07-04..9999-12-31 returns every
vintage (ALFRED): one record per (date, value) with the real-time window
in which that value was the published one. ``realtime_start`` is the day
it became public, which we store as the vintage date.

Free tier: 120 requests/minute. Rate limiting is applied by the caller.
"""

from datetime import date, timedelta
from typing import Any

import httpx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid
from copilot.ports.macro import MacroFetchResult, MacroObservation

PARSER_VERSION = 1
PAGE_SIZE = 100_000  # FRED's maximum
ALL_VINTAGES = {"realtime_start": "1776-07-04", "realtime_end": "9999-12-31"}
ENDPOINT = "/fred/series/observations"
VINTAGE_ENDPOINT = "/fred/series/vintagedates"
MAX_VINTAGES = 1_500
"""Vintage dates per request. FRED's cap is 2,000, but its count of a period can
exceed the listed vintages by one, so we keep a wide margin."""
MISSING = "."


def parse_observations(series_id: str, records: Any) -> list[MacroObservation]:
    """Parse ALFRED observation records. Pure, so stored payloads can be re-parsed."""
    if not isinstance(records, list):
        raise ProviderDataInvalid("fred", f"expected a list, got {type(records).__name__}")
    try:
        return [
            MacroObservation(
                series_id=series_id,
                observation_date=date.fromisoformat(r["date"]),
                vintage_date=date.fromisoformat(r["realtime_start"]),
                value=None if r["value"] == MISSING else float(r["value"]),
            )
            for r in records
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderDataInvalid("fred", f"malformed observation: {exc!r}") from exc


def realtime_windows(vintages: list[date]) -> list[tuple[str, str]]:
    """Back-to-back real-time periods, each spanning at most ``MAX_VINTAGES`` vintages.

    The first starts at the beginning of time and the last runs to 9999-12-31,
    so together they cover every vintage with no gap and no overlap.
    """
    if len(vintages) <= MAX_VINTAGES:
        return [(ALL_VINTAGES["realtime_start"], ALL_VINTAGES["realtime_end"])]
    starts = vintages[::MAX_VINTAGES]
    windows = []
    for i, first in enumerate(starts):
        lo = ALL_VINTAGES["realtime_start"] if i == 0 else first.isoformat()
        hi = (
            (starts[i + 1] - timedelta(days=1)).isoformat()
            if i + 1 < len(starts)
            else ALL_VINTAGES["realtime_end"]
        )
        windows.append((lo, hi))
    return windows


def merge_windows(records: list[dict[str, str]]) -> list[dict[str, str]]:
    """Undo the cuts that window boundaries make in ALFRED records.

    A value that stayed current across a boundary comes back twice: once
    ending on the last day of one window and once starting on the first day
    of the next. Same observation date, same value, and adjacent real-time
    ranges means it's one record, and its true vintage is the earlier start.
    Keeping the second would invent a revision that never happened.
    """
    ordered = sorted(records, key=lambda r: (r["date"], r["realtime_start"]))
    merged: list[dict[str, str]] = []
    for record in ordered:
        last = merged[-1] if merged else None
        if (
            last is not None
            and last["date"] == record["date"]
            and last["value"] == record["value"]
            and last["realtime_end"] != ALL_VINTAGES["realtime_end"]
            and date.fromisoformat(last["realtime_end"]) + timedelta(days=1)
            == date.fromisoformat(record["realtime_start"])
        ):
            merged[-1] = {**last, "realtime_end": record["realtime_end"]}
        else:
            merged.append(record)
    return merged


class FredProvider:
    name = "fred"

    def __init__(self, api_key: str | None, client: httpx.AsyncClient | None = None) -> None:
        if not api_key:
            raise ProviderAuthError(self.name, "COPILOT_FRED_API_KEY is not set")
        self._api_key = api_key
        self._client = client or make_client("https://api.stlouisfed.org")

    async def _pages(self, path: str, params: dict[str, Any], key: str) -> list[Any]:
        """All items under ``key``, following ``offset`` pagination."""
        items: list[Any] = []
        while True:
            page = await get_json(
                self._client,
                self.name,
                path,
                {**params, "api_key": self._api_key, "offset": len(items)},
            )
            batch = page.get(key) if isinstance(page, dict) else None
            if not isinstance(batch, list):
                raise ProviderDataInvalid(self.name, f"response has no {key} list")
            items += batch
            if not batch or len(items) >= int(page.get("count", 0)):
                return items

    async def fetch_series(self, series_id: str, start: date) -> MacroFetchResult:
        """Every vintage of ``series_id`` for observations from ``start`` on.

        FRED answers at most ``MAX_VINTAGES`` vintage dates per request, and a
        daily series has thousands. So we list the vintage dates, ask for
        observations in back-to-back real-time windows, and merge the records
        that a window boundary cut in two (see ``merge_windows``).
        """
        base = {"series_id": series_id, "file_type": "json"}
        vintages = sorted(
            date.fromisoformat(v)
            for v in await self._pages(VINTAGE_ENDPOINT, {**base, "limit": 10_000}, "vintage_dates")
        )
        params: dict[str, Any] = {
            **base,
            "observation_start": start.isoformat(),
            "limit": PAGE_SIZE,
        }
        records: list[Any] = []
        for window_start, window_end in realtime_windows(vintages):
            records += await self._pages(
                ENDPOINT,
                {**params, "realtime_start": window_start, "realtime_end": window_end},
                "observations",
            )
        merged = merge_windows(records)
        return MacroFetchResult(
            source=self.name,
            endpoint=ENDPOINT,
            parser_version=PARSER_VERSION,
            observations=parse_observations(series_id, merged),
            payload=merged,
            request_params={**params, **ALL_VINTAGES},  # never includes the API key
        )

    async def aclose(self) -> None:
        await self._client.aclose()
