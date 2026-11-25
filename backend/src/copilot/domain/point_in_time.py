"""Point-in-time semantics (DDIA ch. 12: event time vs processing time).

A fact has an event time (the session it describes) and a known-at time
(when we learned it). "As of t" means: facts about the past that were
*already known* at t, using the newest version known at t. Anything
learned after t must not influence a result computed for t. That rule
is what keeps backtests free of look-ahead bias.

This module is the executable specification. The SQL reader in
``copilot.repositories.prices`` must agree with it (tested).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

SOURCE_PRIORITY: dict[str, int] = {"tiingo": 0, "yfinance": 1}


@dataclass(frozen=True, slots=True)
class Fact:
    key: Any
    event_date: date
    known_at: datetime
    source: str
    value: Any


def select_as_of(facts: Iterable[Fact], as_of: datetime) -> dict[tuple[Any, date], Fact]:
    """Latest known version per (key, event date) as of ``as_of``.

    Among sources, the preferred one wins (Tiingo over yfinance). Within a
    source, the newest ``known_at`` wins.
    """
    best: dict[tuple[Any, date], Fact] = {}
    for fact in facts:
        if fact.known_at > as_of or fact.event_date > as_of.date():
            continue
        slot = (fact.key, fact.event_date)
        current = best.get(slot)
        if current is None or _rank(fact) < _rank(current):
            best[slot] = fact
    return best


def _rank(fact: Fact) -> tuple[int, float]:
    return SOURCE_PRIORITY.get(fact.source, 99), -fact.known_at.timestamp()
