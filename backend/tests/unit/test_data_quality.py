from datetime import date

from copilot.domain.data_quality import Issue, divergences, missing_sessions, price_jumps

D1, D2, D3, D4 = date(2025, 3, 3), date(2025, 3, 4), date(2025, 3, 5), date(2025, 3, 6)


def test_missing_sessions_counts_from_the_first_bar() -> None:
    bars = {"OLD": {D1, D2, D4}, "NEW": {D3, D4}, "GONE": {D1}}

    issues = missing_sessions(bars, [D1, D2, D3, D4], ["OLD", "NEW", "GONE"])

    assert [(i.symbol, i.session) for i in issues] == [
        ("GONE", D2),
        ("GONE", D3),
        ("GONE", D4),  # stopped trading: every later session is missing
        ("OLD", D3),  # a hole
    ]  # NEW listed on D3 owes nothing before it


def test_price_jumps_flag_big_moves_only() -> None:
    closes = {"SPL": [(D2, 50.0), (D1, 100.0), (D3, 51.0)], "OK": [(D1, 10.0), (D2, 13.9)]}

    issues = price_jumps(closes, max_move=0.4)

    assert issues == [Issue("price_jump", "SPL", D2, {"move": -0.5, "prev": 100.0})]


def test_divergences_compare_only_shared_sessions_of_different_sources() -> None:
    ours = {("A", D1): ("tiingo", 100.0), ("A", D2): ("tiingo", 100.0), ("B", D1): ("x", 10.0)}
    theirs = {("A", D1): ("yfinance", 100.4), ("A", D2): ("yfinance", 101.0), ("B", D1): ("x", 1.0)}

    issues = divergences(ours, theirs, threshold=0.005)

    assert issues == [
        Issue("source_divergence", "A", D2, {"tiingo": 100.0, "yfinance": 101.0, "gap": 0.01})
    ]
