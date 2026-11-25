"""Fixed sample universe for the published backtest report (docs/results/backtest.md).

50 large caps across sectors that were S&P 500 members for the whole
2013-2025 window, plus SPY. Picking today's survivors biases results
upwards (survivorship bias); the report says so. Registers the symbols
locally, no network: `uv run python ../scripts/report_universe.py`.
"""

import asyncio

from copilot.domain.instruments import Instrument
from copilot.infra.db import create_engine, create_session_factory
from copilot.infra.settings import get_settings
from copilot.repositories.instruments import InstrumentRepository

_TICKERS = """
    AAPL MSFT AMZN GOOGL ORCL IBM CSCO INTC QCOM TXN
    JPM BAC WFC C GS JNJ PFE MRK ABT UNH AMGN GILD
    XOM CVX COP SLB KO PEP PG WMT COST HD MCD NKE DIS CMCSA VZ T
    CAT DE HON MMM GE BA UPS UNP LMT NEE DUK SO
"""
REPORT_UNIVERSE = tuple(_TICKERS.split())
BENCHMARK = "SPY"


async def main() -> None:
    engine = create_engine(get_settings())
    sessions = create_session_factory(engine)
    async with sessions() as s, s.begin():
        await InstrumentRepository(s).upsert(
            [Instrument(symbol=x, name=x) for x in REPORT_UNIVERSE]
            + [Instrument(symbol=BENCHMARK, name="SPDR S&P 500 ETF", is_etf=True)]
        )
    await engine.dispose()
    print(f"registered {len(REPORT_UNIVERSE)} stocks + {BENCHMARK}")


if __name__ == "__main__":
    asyncio.run(main())
