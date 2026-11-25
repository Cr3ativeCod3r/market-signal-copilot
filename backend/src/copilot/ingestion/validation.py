"""Validate provider bars before they enter the system of record (DDIA ch. 13).

Integrity is enforced twice: here, with readable reasons, and again by
CHECK constraints in the database. Rejected bars aren't dropped silently.
They go to ``raw.quarantine`` with the reason, so data problems are
visible and auditable.
"""

from dataclasses import asdict, dataclass
from datetime import date

import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaErrors

from copilot.domain.calendar import NyseCalendar
from copilot.ports.market_data import DailyBar


@dataclass(frozen=True, slots=True)
class Rejected:
    bar: DailyBar
    reason: str


_SCHEMA = pa.DataFrameSchema(
    {
        "open": pa.Column(float, pa.Check.gt(0)),
        "high": pa.Column(float, pa.Check.gt(0)),
        "low": pa.Column(float, pa.Check.gt(0)),
        "close": pa.Column(float, pa.Check.gt(0)),
        "volume": pa.Column(int, pa.Check.ge(0)),
    },
    checks=[
        pa.Check(lambda df: df["high"] >= df["low"], name="high_below_low"),
        pa.Check(
            lambda df: (
                (df["high"] >= df[["open", "close"]].max(axis=1))
                & (df["low"] <= df[["open", "close"]].min(axis=1))
            ),
            name="open_close_outside_range",
        ),
    ],
)


def validate_bars(
    bars: list[DailyBar], calendar: NyseCalendar, today: date
) -> tuple[list[DailyBar], list[Rejected]]:
    """Split bars into valid ones and rejected ones with a reason each."""
    if not bars:
        return [], []

    reasons: dict[int, list[str]] = {}
    frame = pd.DataFrame([asdict(b) for b in bars])
    try:
        _SCHEMA.validate(frame, lazy=True)
    except SchemaErrors as err:
        for case in err.failure_cases.itertuples():
            if pd.notna(case.index):
                reasons.setdefault(int(case.index), []).append(str(case.check))

    seen: set[tuple[str, date]] = set()
    for i, bar in enumerate(bars):
        if bar.bar_date > today:
            reasons.setdefault(i, []).append("date_in_future")
        elif not calendar.is_session(bar.bar_date):
            reasons.setdefault(i, []).append("not_a_trading_session")
        key = (bar.symbol, bar.bar_date)
        if key in seen:
            reasons.setdefault(i, []).append("duplicate_date")
        seen.add(key)

    valid = [b for i, b in enumerate(bars) if i not in reasons]
    rejected = [Rejected(bars[i], ", ".join(sorted(set(r)))) for i, r in sorted(reasons.items())]
    return valid, rejected
