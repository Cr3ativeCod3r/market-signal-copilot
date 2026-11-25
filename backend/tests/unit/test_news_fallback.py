from datetime import UTC, date, datetime

from copilot.adapters.resilient import FallbackNewsProvider
from copilot.ports.errors import ProviderUnavailable
from copilot.ports.news import NewsArticle, NewsFetchResult


class Fake:
    def __init__(self, name: str, fail: bool) -> None:
        self.name, self.fail = name, fail

    async def fetch_company_news(self, symbol: str, start: date, end: date) -> NewsFetchResult:
        if self.fail:
            raise ProviderUnavailable(self.name, "down")
        article = NewsArticle("u", "t", "", None, datetime(2025, 1, 2, tzinfo=UTC), (symbol,))
        return NewsFetchResult(self.name, "e", 1, [article], payload=[])


async def test_falls_back_to_second_news_provider() -> None:
    chain = FallbackNewsProvider([Fake("finnhub", fail=True), Fake("marketaux", fail=False)])

    result = await chain.fetch_company_news("AAPL", date(2025, 1, 2), date(2025, 1, 2))

    assert result.source == "marketaux"
