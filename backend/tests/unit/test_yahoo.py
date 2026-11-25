from datetime import date

import pandas as pd
import pytest
from yfinance.exceptions import YFRateLimitError

from copilot.adapters.yahoo import YahooProvider
from copilot.ports.errors import ProviderRateLimited, ProviderUnavailable


def _frame() -> pd.DataFrame:
    index = pd.DatetimeIndex(["2025-01-02", "2025-01-03"]).tz_localize("America/New_York")
    return pd.DataFrame(
        {
            "Open": [589.39, 587.53],
            "High": [591.13, 592.60],
            "Low": [580.50, 586.43],
            "Close": [584.64, 591.95],
            "Adj Close": [573.38, 580.54],
            "Volume": [50204000, 37888500],
        },
        index=index,
    )


async def test_maps_dataframe_to_bars_and_payload() -> None:
    seen: list[str] = []

    def fake(symbol: str, start: date, end: date) -> pd.DataFrame:
        seen.append(symbol)
        return _frame()

    result = await YahooProvider(fake).fetch_daily("BRK.B", date(2025, 1, 2), date(2025, 1, 3))

    assert seen == ["BRK-B"]
    assert [b.bar_date for b in result.bars] == [date(2025, 1, 2), date(2025, 1, 3)]
    assert result.bars[0].adj_close == pytest.approx(573.38)
    assert result.bars[0].symbol == "BRK.B"
    assert result.payload[1]["date"] == "2025-01-03"


async def test_empty_history_returns_no_bars() -> None:
    result = await YahooProvider(lambda *_: pd.DataFrame()).fetch_daily(
        "SPY", date(2025, 7, 4), date(2025, 7, 4)
    )
    assert result.bars == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [(YFRateLimitError(), ProviderRateLimited), (RuntimeError("boom"), ProviderUnavailable)],
)
async def test_library_errors_are_typed(error: Exception, expected: type[Exception]) -> None:
    def fail(*_: object) -> pd.DataFrame:
        raise error

    with pytest.raises(expected):
        await YahooProvider(fail).fetch_daily("SPY", date(2025, 1, 2), date(2025, 1, 3))
