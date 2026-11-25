import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from copilot.adapters.tiingo import TiingoProvider, parse_daily
from copilot.ports.errors import ProviderAuthError, ProviderDataInvalid, ProviderNotFound

FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures/tiingo/brk_b_2025-01.json").read_text())
URL = "https://api.tiingo.com/tiingo/daily/BRK-B/prices"


@respx.mock
async def test_fetches_and_parses_daily_bars() -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(200, json=FIXTURE))
    provider = TiingoProvider("key-123")

    result = await provider.fetch_daily("BRK.B", date(2025, 1, 2), date(2025, 1, 3))

    request = route.calls.last.request
    assert request.headers["Authorization"] == "Token key-123"
    assert request.url.params["startDate"] == "2025-01-02"
    assert [b.bar_date for b in result.bars] == [date(2025, 1, 2), date(2025, 1, 3)]
    assert result.bars[0].symbol == "BRK.B"
    assert result.bars[0].close == 452.5
    assert result.payload == FIXTURE
    assert (result.source, result.parser_version) == ("tiingo", 1)


@respx.mock
async def test_unknown_symbol_is_not_found() -> None:
    respx.get(URL).mock(return_value=httpx.Response(404, json={"detail": "Not found."}))

    with pytest.raises(ProviderNotFound):
        await TiingoProvider("k").fetch_daily("BRK.B", date(2025, 1, 2), date(2025, 1, 3))


def test_empty_range_is_not_an_error() -> None:
    assert parse_daily("SPY", []) == []


@pytest.mark.parametrize(
    "payload",
    [
        {"detail": "error"},  # object instead of list
        [{"date": "2025-01-02", "close": 1}],  # missing fields
        [{**FIXTURE[0], "volume": "lots"}],  # wrong type
    ],
)
def test_malformed_payloads_are_rejected(payload: object) -> None:
    with pytest.raises(ProviderDataInvalid):
        parse_daily("SPY", payload)


def test_missing_api_key_fails_fast() -> None:
    with pytest.raises(ProviderAuthError, match="COPILOT_TIINGO_API_KEY"):
        TiingoProvider(None)
