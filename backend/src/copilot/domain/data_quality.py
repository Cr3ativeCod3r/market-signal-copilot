"""Data quality checks: trust, but verify (DDIA ch. 13).

Constraints and validation keep bad records out of ``raw`` (integrity).
They can't catch everything a free data source gets wrong: a session
that never arrived, a split the provider forgot to adjust, a close that
disagrees with another source. These checks look for exactly that after
the fact. They are pure functions over plain data, so the nightly job
only gathers inputs and stores what they return.
"""

import itertools
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

Check = Literal["missing_session", "price_jump", "source_divergence"]


@dataclass(frozen=True, slots=True)
class Issue:
    check: Check
    symbol: str
    session: date
    detail: dict[str, Any] = field(default_factory=dict)


def missing_sessions(
    bar_dates: Mapping[str, set[date]],
    sessions: Sequence[date],
    expected: Iterable[str],
) -> list[Issue]:
    """Sessions in the window without a bar, for each symbol expected to trade.

    A symbol only owes bars from its first bar in the window on, so a new
    listing doesn't count as missing history.
    """
    issues = []
    for symbol in sorted(expected):
        have = bar_dates.get(symbol, set())
        first = min(have) if have else sessions[0]
        issues += [
            Issue("missing_session", symbol, day)
            for day in sessions
            if day >= first and day not in have
        ]
    return issues


def price_jumps(closes: Mapping[str, Sequence[tuple[date, float]]], max_move: float) -> list[Issue]:
    """Day-over-day moves of the adjusted close larger than ``max_move``.

    A stock can fall 40% in a day, but in adjusted prices such a move is
    far more often an unadjusted split or a bad print. Each one is worth
    a look, not an automatic fix.
    """
    issues = []
    for symbol, series in sorted(closes.items()):
        ordered = sorted(series)
        for (_, prev), (day, close) in itertools.pairwise(ordered):
            if prev > 0 and abs(close / prev - 1) > max_move:
                move = round(close / prev - 1, 4)
                issues.append(Issue("price_jump", symbol, day, {"move": move, "prev": prev}))
    return issues


def divergences(
    stored: Mapping[tuple[str, date], tuple[str, float]],
    other: Mapping[tuple[str, date], tuple[str, float]],
    threshold: float,
) -> list[Issue]:
    """Closes that two sources report differently by more than ``threshold``.

    Keys are (symbol, session); values are (source, close). Only sessions
    both sides have are compared, and only between different sources.
    """
    issues = []
    for key in sorted(stored.keys() & other.keys()):
        (source_a, a), (source_b, b) = stored[key], other[key]
        if source_a == source_b or a <= 0:
            continue
        gap = abs(b / a - 1)
        if gap > threshold:
            symbol, day = key
            issues.append(
                Issue(
                    "source_divergence",
                    symbol,
                    day,
                    {source_a: a, source_b: b, "gap": round(gap, 4)},
                )
            )
    return issues
