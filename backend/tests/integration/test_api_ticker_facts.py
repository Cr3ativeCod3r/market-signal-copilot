from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.seed import MODEL as SENTIMENT_MODEL
from tests.integration.tool_data import NOW, SIGNAL_MODEL, seed_tool_data


async def test_signal_risk_and_news_for_one_stock(engine: AsyncEngine, api_factory: Any) -> None:
    await seed_tool_data(engine)
    app = api_factory(NOW, sentiment_model_version=SENTIMENT_MODEL)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        signal = await c.get("/v1/tickers/toola/signal", params={"model": SIGNAL_MODEL})
        news = await c.get("/v1/tickers/TOOLA/news", params={"days": 30})
        no_signal = await c.get("/v1/tickers/TOOLN/signal", params={"model": SIGNAL_MODEL})
        unknown = await c.get("/v1/tickers/NOPE/news")
        too_far = await c.get("/v1/tickers/TOOLA/news", params={"days": 365})

    assert signal.status_code == 200
    body = signal.json()
    assert (body["signal"]["symbol"], body["signal"]["score"]) == ("TOOLA", 0.7)
    assert body["signal"]["signal_status"] == "delayed"
    assert (body["risk"]["var_1d"], body["risk"]["stop_price"]) == (0.031, 90.13)
    assert news.status_code == 200
    assert news.json()["article_count"] == 3
    assert [h["title"] for h in news.json()["headlines"]][:2] == ["toola-up", "toola-down"]
    assert no_signal.status_code == 404
    assert no_signal.json()["detail"].startswith("No signal for TOOLN")
    assert unknown.status_code == 404
    assert too_far.status_code == 422
