"""Filings port: material corporate events (SEC 8-K)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class CorporateEvent:
    accession: str
    symbol: str
    form: str
    items: tuple[str, ...]
    """8-K item codes, e.g. 2.02 (results), 5.02 (officer changes)."""
    filed_at: datetime
    url: str


class FilingsProvider(Protocol):
    name: str

    async def recent_8k(self, symbol: str, cik: int) -> list[CorporateEvent]: ...
