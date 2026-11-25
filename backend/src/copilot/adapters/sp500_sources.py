"""Parsers for free S&P 500 membership sources.

- Current constituents (with CIK and GICS sector): Wikipedia's
  "List of S&P 500 companies" table ``#constituents``.
- Historical membership: daily snapshots from the MIT-licensed
  ``hanshof/sp500_constituents`` dataset (``date,tickers`` CSV, 1996+).

Both are unofficial. Known limits: the history file can lag by months,
former members have no name/CIK, and ticker renames look like a removal
plus an addition.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date

import pandas as pd

from copilot.domain.instruments import Instrument

WIKIPEDIA_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
HISTORY_URL = (
    "https://raw.githubusercontent.com/hanshof/sp500_constituents/main/"
    "sp_500_historical_components.csv"
)


def canonical_symbol(raw: str) -> str:
    """Share classes use a dot in our canonical form (``BRK.B``, not ``BRK-B``)."""
    return raw.strip().upper().replace("-", ".")


def parse_wikipedia_constituents(html: str) -> list[Instrument]:
    table = pd.read_html(io.StringIO(html), attrs={"id": "constituents"}, flavor="lxml")[0]
    result = []
    for row in table.itertuples(index=False):
        added = pd.to_datetime(str(row[5]), errors="coerce")
        result.append(
            Instrument(
                symbol=canonical_symbol(str(row[0])),
                name=str(row[1]),
                sector=str(row[2]),
                cik=int(row[6]),
                sp500_added=None if pd.isna(added) else added.date(),
            )
        )
    return result


@dataclass(frozen=True, slots=True)
class MembershipSpan:
    first_seen: date
    last_seen: date
    removed: date | None
    """First snapshot date on which the symbol was no longer a member."""


def parse_membership_history(csv_text: str) -> dict[str, MembershipSpan]:
    """Collapse daily snapshots into one membership span per symbol.

    Simplification: a symbol that left and later rejoined gets a single
    span from first to last appearance.
    """
    snapshots: list[tuple[date, set[str]]] = []
    for row in csv.DictReader(io.StringIO(csv_text)):
        tickers = {canonical_symbol(t) for t in row["tickers"].split(",") if t.strip()}
        snapshots.append((date.fromisoformat(row["date"]), tickers))
    snapshots.sort(key=lambda item: item[0])

    first: dict[str, date] = {}
    last: dict[str, date] = {}
    for day, tickers in snapshots:
        for symbol in tickers:
            first.setdefault(symbol, day)
            last[symbol] = day

    next_snapshot = {d: snapshots[i + 1][0] for i, (d, _) in enumerate(snapshots[:-1])}
    latest = snapshots[-1][0] if snapshots else None
    return {
        symbol: MembershipSpan(
            first_seen=first[symbol],
            last_seen=last[symbol],
            removed=None if last[symbol] == latest else next_snapshot[last[symbol]],
        )
        for symbol in first
    }
