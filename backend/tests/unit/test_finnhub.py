import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from copilot.adapters.finnhub import FinnhubNewsProvider, parse_company_news
from copilot.ports.errors import ProviderDataInvalid, ProviderRateLimited

FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures/finnhub/aapl_news.json").read_text())


@respx.mock
async def test_fetches_company_news() -> None:
    route = respx.get("https://finnhub.io/api/v1/company-news").mock(
        return_value=httpx.Response(200, json=FIXTURE)
    )

    result = await FinnhubNewsProvider("tok").fetch_company_news(
        "AAPL", date(2025, 1, 1), date(2025, 1, 3)
    )

    assert route.calls.last.request.headers["X-Finnhub-Token"] == "tok"
    assert [a.title for a in result.articles] == [
        "Apple shares rise after record holiday quarter",
        "Supplier warns on iPhone demand",
    ]  # empty headline skipped
    first = result.articles[0]
    assert first.published_at == datetime(2025, 1, 2, 14, tzinfo=UTC)
    assert first.symbols == ("AAPL",)
    assert result.articles[1].summary == ""


@respx.mock
async def test_rate_limit_is_typed() -> None:
    respx.get("https://finnhub.io/api/v1/company-news").mock(return_value=httpx.Response(429))

    with pytest.raises(ProviderRateLimited):
        await FinnhubNewsProvider("tok").fetch_company_news(
            "AAPL", date(2025, 1, 1), date(2025, 1, 3)
        )


def test_malformed_payload() -> None:
    with pytest.raises(ProviderDataInvalid):
        parse_company_news("AAPL", [{"headline": "x", "url": "u", "datetime": "soon"}])
