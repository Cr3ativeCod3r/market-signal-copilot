from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from copilot.domain.grounding import check_grounding

SIGNAL: dict[str, Any] = {
    "symbol": "AAPL",
    "as_of_date": "2025-11-24",
    "score": 0.2345,
    "momentum_12_1": 0.1412,
    "volatility_21d": 0.1631,
    "last_close": 355.58,
    "var_confidence": 0.95,
    "var_1d": 0.0321,
    "excess_cagr": -0.0488,
    "signal_sessions_behind": 253,
    "volume": 1234567,
}
NEWS = {"headlines": [{"title": "Apple shares jump 4% after earnings"}], "article_count": 2}


@pytest.mark.parametrize(
    "answer",
    [
        "The score is 0.2345.",
        "The score is about 0.23.",  # rounded to the shown decimals
        "One-day VaR is 3.21% at 95% confidence.",  # percentages of fractions
        "VaR of 3.2% means a loss of about 3% on a bad day.",
        "Excess CAGR was 4.88% below the benchmark.",  # sign dropped in words
        "Excess CAGR was -0.0488.",
        "12-1 momentum is 14.12% and 21-day volatility is 16.31%.",  # digits from field names
        "The last close was $355.58 and volume 1,234,567.",
        "The signal from 2025-11-24 is 253 sessions old.",
        "Two articles appeared; one says shares jumped 4%.",  # numbers in tool text
        "The signal is neutral and the news is mixed.",  # no numbers at all
    ],
)
def test_quoted_numbers_are_grounded(answer: str) -> None:
    report = check_grounding(answer, [SIGNAL, NEWS])

    assert report.grounded, report.ungrounded


@pytest.mark.parametrize(
    ("answer", "invented"),
    [
        ("The price target is $420.", ["$420"]),
        ("Expect a 12.5% return next month.", ["12.5%"]),
        ("The score is 0.2346.", ["0.2346"]),  # one digit off is still made up
        ("The signal dates from 2025-11-21.", ["2025-11-21"]),
        ("Sharpe 1.8 and VaR 3.21%.", ["1.8"]),
    ],
)
def test_invented_numbers_are_flagged(answer: str, invented: list[str]) -> None:
    report = check_grounding(answer, [SIGNAL, NEWS])

    assert not report.grounded
    assert list(report.ungrounded) == invented


def test_rate_counts_numbers_and_dates() -> None:
    report = check_grounding("Score 0.2345 on 2025-11-24, target 420.", [SIGNAL])

    assert report.checked == 3
    assert report.rate == pytest.approx(2 / 3)
    assert check_grounding("No numbers.", []).rate == 1.0


@given(st.floats(min_value=-1e6, max_value=1e6, allow_nan=False).map(lambda x: round(x, 4)))
def test_any_tool_value_quoted_verbatim_is_grounded(value: float) -> None:
    answer = f"The value is {value:.4f}."

    assert check_grounding(answer, [{"x": value}]).grounded
