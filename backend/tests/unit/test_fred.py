import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from copilot.adapters.fred import FredProvider, parse_observations
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid, ProviderRateLimited
from copilot.ports.macro import MacroObservation

FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures/fred/t10y2y_vintages.json").read_text())
URL = "https://api.stlouisfed.org/fred/series/observations"


@respx.mock
async def test_fetches_every_vintage() -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(200, json=FIXTURE))

    result = await FredProvider("key-1").fetch_series("T10Y2Y", date(2025, 1, 2))

    params = route.calls.last.request.url.params
    assert (params["realtime_start"], params["realtime_end"]) == ("1776-07-04", "9999-12-31")
    assert params["series_id"] == "T10Y2Y"
    assert result.observations[:2] == [
        MacroObservation("T10Y2Y", date(2025, 1, 2), date(2025, 1, 3), 0.31),
        MacroObservation("T10Y2Y", date(2025, 1, 2), date(2025, 1, 8), 0.33),  # revision
    ]
    assert result.observations[3].value is None  # "." means no value published
    assert result.payload == FIXTURE["observations"]


@respx.mock
async def test_api_key_never_lands_in_stored_request_params() -> None:
    respx.get(URL).mock(return_value=httpx.Response(200, json=FIXTURE))

    result = await FredProvider("secret-key").fetch_series("T10Y2Y", date(2025, 1, 2))

    assert "secret-key" not in json.dumps(result.request_params)


@respx.mock
async def test_pages_through_large_series() -> None:
    rows = FIXTURE["observations"]
    pages = [
        {**FIXTURE, "count": 4, "offset": 0, "observations": rows[:3]},
        {**FIXTURE, "count": 4, "offset": 3, "observations": rows[3:]},
    ]
    route = respx.get(URL).mock(side_effect=[httpx.Response(200, json=p) for p in pages])

    result = await FredProvider("k").fetch_series("T10Y2Y", date(2025, 1, 2))

    assert [c.request.url.params["offset"] for c in route.calls] == ["0", "3"]
    assert len(result.observations) == 4


@respx.mock
async def test_rate_limit_is_typed() -> None:
    respx.get(URL).mock(return_value=httpx.Response(429, headers={"Retry-After": "7"}))

    with pytest.raises(ProviderRateLimited) as info:
        await FredProvider("k").fetch_series("DFF", date(2025, 1, 1))
    assert info.value.retry_after == 7


@respx.mock
async def test_error_body_without_observations_is_invalid() -> None:
    respx.get(URL).mock(return_value=httpx.Response(200, json={"error_code": 400}))

    with pytest.raises(ProviderDataInvalid):
        await FredProvider("k").fetch_series("DFF", date(2025, 1, 1))


@pytest.mark.parametrize(
    "records",
    [
        {"date": "2025-01-02"},  # not a list
        [{"date": "2025-01-02", "value": "1"}],  # no realtime_start
        [{"date": "2025-01-02", "realtime_start": "2025-01-03", "value": "n/a"}],
    ],
)
def test_malformed_records_are_rejected(records: object) -> None:
    with pytest.raises(ProviderDataInvalid):
        parse_observations("DFF", records)


def test_missing_api_key_fails_fast() -> None:
    with pytest.raises(ProviderAuthError, match="COPILOT_FRED_API_KEY"):
        FredProvider(None)
