"""Build the investable universe: S&P 500 members past and present + ETFs."""

from collections.abc import Mapping, Sequence

from copilot.adapters.sp500_sources import MembershipSpan
from copilot.domain.instruments import Instrument

BENCHMARK_ETFS: dict[str, str] = {
    "SPY": "SPDR S&P 500 ETF Trust",
    "XLB": "Materials Select Sector SPDR",
    "XLC": "Communication Services Select Sector SPDR",
    "XLE": "Energy Select Sector SPDR",
    "XLF": "Financial Select Sector SPDR",
    "XLI": "Industrial Select Sector SPDR",
    "XLK": "Technology Select Sector SPDR",
    "XLP": "Consumer Staples Select Sector SPDR",
    "XLRE": "Real Estate Select Sector SPDR",
    "XLU": "Utilities Select Sector SPDR",
    "XLV": "Health Care Select Sector SPDR",
    "XLY": "Consumer Discretionary Select Sector SPDR",
}


def build_universe(
    current: Sequence[Instrument],
    history: Mapping[str, MembershipSpan],
) -> list[Instrument]:
    """Merge current constituents with former members and benchmark ETFs.

    Former members are kept with a removal date so backtests can use
    point-in-time membership (limits survivorship bias). The history
    dataset can lag, so a current member is never marked removed.
    """
    by_symbol: dict[str, Instrument] = {}
    for inst in current:
        span = history.get(inst.symbol)
        added = inst.sp500_added or (span.first_seen if span else None)
        by_symbol[inst.symbol] = Instrument(
            symbol=inst.symbol,
            name=inst.name,
            cik=inst.cik,
            sector=inst.sector,
            sp500_added=added,
            sp500_removed=None,
        )

    for symbol, span in history.items():
        if symbol in by_symbol or span.removed is None:
            continue
        by_symbol[symbol] = Instrument(
            symbol=symbol,
            name=symbol,  # names of former members aren't in the free dataset
            sp500_added=span.first_seen,
            sp500_removed=span.removed,
        )

    for symbol, name in BENCHMARK_ETFS.items():
        by_symbol.setdefault(symbol, Instrument(symbol=symbol, name=name, is_etf=True))

    return sorted(by_symbol.values(), key=lambda i: i.symbol)
