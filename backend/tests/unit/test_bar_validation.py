from dataclasses import replace
from datetime import date

from copilot.domain.calendar import NyseCalendar
from copilot.ingestion.validation import validate_bars
from copilot.ports.market_data import DailyBar

GOOD = DailyBar("SPY", date(2025, 1, 2), open=10, high=12, low=9, close=11, adj_close=11, volume=5)
TODAY = date(2025, 1, 10)


def _check(*bars: DailyBar) -> tuple[list[DailyBar], dict[date, str]]:
    valid, rejected = validate_bars(list(bars), NyseCalendar(), TODAY)
    return valid, {r.bar.bar_date: r.reason for r in rejected}


def test_good_bars_pass() -> None:
    assert _check(GOOD) == ([GOOD], {})


def test_rejects_with_readable_reasons() -> None:
    bad_range = replace(GOOD, bar_date=date(2025, 1, 3), high=8)
    negative = replace(GOOD, bar_date=date(2025, 1, 6), volume=-1)
    holiday = replace(GOOD, bar_date=date(2025, 1, 1))
    future = replace(GOOD, bar_date=date(2025, 2, 3))

    valid, reasons = _check(GOOD, bad_range, negative, holiday, future)

    assert valid == [GOOD]
    assert "high_below_low" in reasons[date(2025, 1, 3)]
    assert "greater_than_or_equal_to(0)" in reasons[date(2025, 1, 6)]
    assert reasons[date(2025, 1, 1)] == "not_a_trading_session"
    assert reasons[date(2025, 2, 3)] == "date_in_future"


def test_duplicate_dates_are_rejected() -> None:
    valid, reasons = _check(GOOD, replace(GOOD, close=11.5))
    assert valid == [GOOD]
    assert reasons == {date(2025, 1, 2): "duplicate_date"}


def test_empty_input() -> None:
    assert _check() == ([], {})
