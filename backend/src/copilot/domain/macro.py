"""Macro regime features, point-in-time over ALFRED vintages (DDIA ch. 12).

Each macro value has three times: the period it describes
(``observation_date``), the day it was first published (``vintage_date``)
and when we fetched it (``known_at``). A vintage published on day D
counts as available from the *end* of D in New York. That's
conservative by up to a day (most FRED updates land in the morning) but
it never depends on the hour of a release, which ALFRED doesn't record.
Regime features move slowly, so one day of lag costs nothing.

``regime_as_of`` is the executable specification for one cutoff.
``regime_timeline`` computes many sessions in one sweep and is tested
against it.
"""

import bisect
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")

VIX = "VIXCLS"
TERM_SPREAD = "T10Y2Y"
FED_FUNDS = "DFF"
FED_FUNDS_LOOKBACK = timedelta(days=91)


@dataclass(frozen=True, slots=True)
class MacroFact:
    series_id: str
    observation_date: date
    vintage_date: date
    value: float | None
    known_at: datetime


@dataclass(frozen=True, slots=True)
class MacroRegime:
    vix: float | None
    term_spread: float | None
    curve_inverted: float | None
    """1.0 when the 10Y-2Y spread is negative, 0.0 otherwise."""
    fed_funds_change_3m: float | None
    """Fed funds now minus ~3 months ago, in percentage points."""
    latest: Mapping[str, date]
    """Newest observation date per series, for staleness checks."""

    def as_features(self) -> dict[str, float | None]:
        return {
            "vix": self.vix,
            "term_spread": self.term_spread,
            "curve_inverted": self.curve_inverted,
            "fed_funds_change_3m": self.fed_funds_change_3m,
        }


def available_at(vintage_date: date) -> datetime:
    """When a vintage may be used: midnight after its publication day, New York time."""
    return datetime.combine(vintage_date + timedelta(days=1), time(), NEW_YORK)


class _Series:
    """Observation date → value for one series, as currently known."""

    def __init__(self) -> None:
        self.dates: list[date] = []
        self.values: dict[date, float | None] = {}

    def put(self, day: date, value: float | None) -> None:
        if day not in self.values:
            bisect.insort(self.dates, day)
        self.values[day] = value

    def last_on_or_before(self, day: date) -> tuple[date, float] | None:
        index = bisect.bisect_right(self.dates, day)
        while index > 0:
            index -= 1
            candidate = self.dates[index]
            value = self.values[candidate]
            if value is not None:
                return candidate, value
        return None


def _regime(series: Mapping[str, _Series], day: date) -> MacroRegime:
    def last(series_id: str, on: date = day) -> tuple[date, float] | None:
        known = series.get(series_id)
        return known.last_on_or_before(on) if known else None

    vix, spread, funds = last(VIX), last(TERM_SPREAD), last(FED_FUNDS)
    funds_before = last(FED_FUNDS, day - FED_FUNDS_LOOKBACK)
    return MacroRegime(
        vix=vix[1] if vix else None,
        term_spread=spread[1] if spread else None,
        curve_inverted=float(spread[1] < 0) if spread else None,
        fed_funds_change_3m=funds[1] - funds_before[1] if funds and funds_before else None,
        latest={k: v[0] for k, v in ((VIX, vix), (TERM_SPREAD, spread), (FED_FUNDS, funds)) if v},
    )


def _ordered(facts: Iterable[MacroFact], known_by: datetime) -> list[MacroFact]:
    usable = [f for f in facts if f.known_at <= known_by]
    return sorted(usable, key=lambda f: (f.vintage_date, f.series_id, f.observation_date))


def regime_as_of(facts: Iterable[MacroFact], cutoff: datetime, known_by: datetime) -> MacroRegime:
    """Regime on ``cutoff.date()``: vintages public by ``cutoff``, fetched by ``known_by``."""
    series: dict[str, _Series] = {}
    for fact in _ordered(facts, known_by):
        if available_at(fact.vintage_date) <= cutoff:
            series.setdefault(fact.series_id, _Series()).put(fact.observation_date, fact.value)
    return _regime(series, cutoff.date())


def regime_timeline(
    facts: Iterable[MacroFact], cutoffs: Sequence[datetime], known_by: datetime
) -> list[MacroRegime]:
    """``regime_as_of`` for many cutoffs in one pass over the vintages."""
    ordered = _ordered(facts, known_by)
    series: dict[str, _Series] = {}
    results: dict[datetime, MacroRegime] = {}
    position = 0
    for cutoff in sorted(set(cutoffs)):
        while position < len(ordered) and available_at(ordered[position].vintage_date) <= cutoff:
            fact = ordered[position]
            series.setdefault(fact.series_id, _Series()).put(fact.observation_date, fact.value)
            position += 1
        results[cutoff] = _regime(series, cutoff.date())
    return [results[c] for c in cutoffs]
