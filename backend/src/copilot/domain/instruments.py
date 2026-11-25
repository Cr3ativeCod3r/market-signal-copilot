"""Instrument reference data."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Instrument:
    """A tradable US-listed security in the universe."""

    symbol: str
    name: str
    cik: int | None = None
    exchange: str | None = None
    sector: str | None = None
    is_etf: bool = False
    sp500_added: date | None = None
    sp500_removed: date | None = None

    def __post_init__(self) -> None:
        if not self.symbol or self.symbol != self.symbol.upper():
            raise ValueError(f"symbol must be non-empty upper case: {self.symbol!r}")

    def in_sp500_on(self, day: date) -> bool:
        """Point-in-time index membership (unknown add date counts as 'always')."""
        added_ok = self.sp500_added is None or self.sp500_added <= day
        not_removed = self.sp500_removed is None or day < self.sp500_removed
        return added_ok and not_removed and not self.is_etf
