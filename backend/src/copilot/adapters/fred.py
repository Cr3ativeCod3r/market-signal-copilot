"""FRED / ALFRED macro series with full vintage history.

Docs: https://fred.stlouisfed.org/docs/api/fred/series_observations.html
Asking for the real-time period 1776-07-04..9999-12-31 returns every
vintage (ALFRED): one record per (date, value) with the real-time window
in which that value was the published one. ``realtime_start`` is the day
it became public, which we store as the vintage date.

Free tier: 120 requests/minute. Rate limiting is applied by the caller.
"""

from datetime import date
from typing import Any

import httpx

from copilot.infra.http import get_json, make_client
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid
from copilot.ports.macro import MacroFetchResult, MacroObservation

PARSER_VERSION = 1
PAGE_SIZE = 100_000  # FRED's maximum
ALL_VINTAGES = {"realtime_start": "1776-07-04", "realtime_end": "9999-12-31"}
ENDPOINT = "/fred/series/observations"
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


class FredProvider:
    name = "fred"

    def __init__(self, api_key: str | None, client: httpx.AsyncClient | None = None) -> None:
        if not api_key:
            raise ProviderAuthError(self.name, "COPILOT_FRED_API_KEY is not set")
        self._api_key = api_key
        self._client = client or make_client("https://api.stlouisfed.org")

    async def fetch_series(self, series_id: str, start: date) -> MacroFetchResult:
        """Every vintage of ``series_id`` for observations from ``start`` on.

        Pages through results with ``offset``: a daily series with decades of
        vintages can exceed one page.
        """
        params: dict[str, Any] = {
            "series_id": series_id,
            "observation_start": start.isoformat(),
            "file_type": "json",
            "limit": PAGE_SIZE,
            **ALL_VINTAGES,
        }
        records: list[Any] = []
        while True:
            page = await get_json(
                self._client,
                self.name,
                ENDPOINT,
                {**params, "api_key": self._api_key, "offset": len(records)},
            )
            batch = page.get("observations") if isinstance(page, dict) else None
            if not isinstance(batch, list):
                raise ProviderDataInvalid(self.name, "response has no observations list")
            records += batch
            if not batch or len(records) >= int(page.get("count", 0)):
                break
        return MacroFetchResult(
            source=self.name,
            endpoint=ENDPOINT,
            parser_version=PARSER_VERSION,
            observations=parse_observations(series_id, records),
            payload=records,
            request_params=params,  # never includes the API key
        )

    async def aclose(self) -> None:
        await self._client.aclose()
