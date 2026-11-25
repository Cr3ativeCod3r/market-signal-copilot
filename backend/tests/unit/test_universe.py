from datetime import date
from pathlib import Path

from copilot.adapters.sp500_sources import (
    canonical_symbol,
    parse_membership_history,
    parse_wikipedia_constituents,
)
from copilot.services.universe import BENCHMARK_ETFS, build_universe

FIXTURES = Path(__file__).parents[1] / "fixtures"
current = parse_wikipedia_constituents((FIXTURES / "sp500_constituents.html").read_text())
history = parse_membership_history((FIXTURES / "sp500_history.csv").read_text())


def test_canonical_symbol_uses_dot_for_share_classes() -> None:
    assert canonical_symbol(" brk-b ") == "BRK.B"


def test_parses_current_constituents_with_cik_and_sector() -> None:
    aapl = next(i for i in current if i.symbol == "AAPL")
    assert (aapl.cik, aapl.sector, aapl.sp500_added) == (
        320193,
        "Information Technology",
        date(1982, 11, 30),
    )


def test_history_marks_removal_at_first_snapshot_without_symbol() -> None:
    assert history["OLDCO"].removed == date(2021, 6, 1)
    assert history["AAPL"].removed is None
    assert history["NEWCO"].first_seen == date(2021, 6, 1)


def test_universe_keeps_former_members_and_adds_etfs() -> None:
    universe = {i.symbol: i for i in build_universe(current, history)}

    assert universe["OLDCO"].sp500_removed == date(2021, 6, 1)
    assert universe["OLDCO"].in_sp500_on(date(2021, 1, 1))
    assert not universe["OLDCO"].in_sp500_on(date(2021, 7, 1))
    assert universe["NEWCO"].sp500_added == date(2021, 6, 1)  # falls back to history
    assert set(BENCHMARK_ETFS) <= set(universe)
    assert universe["SPY"].is_etf
    assert not universe["SPY"].in_sp500_on(date(2021, 1, 1))
