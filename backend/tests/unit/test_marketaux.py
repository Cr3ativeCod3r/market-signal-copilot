from datetime import UTC, date, datetime

import httpx
import pytest
import respx

from copilot.adapters.marketaux import MarketauxNewsProvider, parse_news
from copilot.ports.errors import ProviderDataInvalid

PAYLOAD = {
    "meta": {"found": 1},
    "data": [
        {
            "uuid": "u1",
            "title": "Apple and Microsoft lead tech rally",
            "description": "Big tech gained on Thursday.",
            "url": "https://news.example.com/tech-rally",
            "published_at": "2025-01-02T15:30:00.000000Z",
            "source": "example.com",
            "entities": [{"symbol": "AAPL"}, {"symbol": "MSFT"}],
        }
    ],
}


@respx.mock
async def test_parses_entities_and_never_stores_the_token() -> None:
    route = respx.get("https://api.marketaux.com/v1/news/all").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )

    result = await MarketauxNewsProvider("secret").fetch_company_news(
        "AAPL", date(2025, 1, 2), date(2025, 1, 2)
    )

    assert route.calls.last.request.url.params["api_token"] == "secret"
    assert "secret" not in str(result.request_params)
    article = result.articles[0]
    assert article.symbols == ("AAPL", "MSFT")
    assert article.published_at == datetime(2025, 1, 2, 15, 30, tzinfo=UTC)


def test_rejects_unexpected_shape() -> None:
    with pytest.raises(ProviderDataInvalid):
        parse_news("AAPL", [{"title": "x"}])
