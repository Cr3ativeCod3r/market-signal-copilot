"""Grounding check: every number in an answer must come from a tool result.

The LLM never computes numbers (CLAUDE.md rule 9). It may only quote
what a deterministic tool returned. This check makes that rule testable
instead of a hope: it pulls every number and date out of the answer and
looks for each one among the tool outputs. Anything it cannot find is
reported as ungrounded, and the user is told.

A number counts as grounded when it equals a tool value as written, or
after the usual ways of quoting one:

- rounded to the decimals the answer shows (0.2345 quoted as 0.23);
- as a percentage (0.0321 quoted as 3.21% or 3.2%);
- without its sign (a VaR of -0.03 quoted as "a 3% loss").

Numbers inside field names count too, so "21-day volatility" is fine
when a tool returned ``volatility_21d``. Dates must match a date that a
tool returned. A tool's text (headlines) is also a source.

The check is deliberately lenient about form and strict about origin:
it can't tell whether a number is used in the right sentence, only that
the model didn't make it up.
"""

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

MINUS = "\u2212"
"""Unicode minus sign, which models sometimes write instead of a hyphen."""
_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:[T ][\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?\b")
_NUMBER = re.compile(
    r"(?<![\w.])(?P<sign>[-+\u2212])?\$?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<pct>\s?%)?(?![\w])"
)
_KEY_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True, slots=True)
class GroundingReport:
    checked: int
    """Numbers and dates found in the answer."""
    ungrounded: tuple[str, ...]
    """Those that no tool returned, as written in the answer."""

    @property
    def grounded(self) -> bool:
        return not self.ungrounded

    @property
    def rate(self) -> float:
        """Share of checked numbers that were grounded (1.0 when there were none)."""
        return 1.0 if self.checked == 0 else 1 - len(self.ungrounded) / self.checked


@dataclass(slots=True)
class _Sources:
    numbers: set[float]
    dates: set[str]


def _collect(value: Any, into: _Sources) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        if math.isfinite(value):
            into.numbers.add(float(value))
    elif isinstance(value, str):
        _collect_text(value, into)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            into.numbers.update(float(d) for d in _KEY_DIGITS.findall(str(key)))
            _collect(item, into)
    elif isinstance(value, Iterable):
        for item in value:
            _collect(item, into)


def _collect_text(text: str, into: _Sources) -> None:
    for m in _DATE.finditer(text):
        year, month, day = m.groups()
        into.dates.add(f"{year}-{month}-{day}")
        into.numbers.add(float(year))
    for number in _numbers(_DATE.sub(" ", text)):
        into.numbers.add(number[1])


def _numbers(text: str) -> list[tuple[str, float, int]]:
    """(as written, value, decimals shown) for each number in ``text``."""
    found = []
    for m in _NUMBER.finditer(text):
        digits = m.group("num").replace(",", "")
        value = float(digits)
        if m.group("sign") in ("-", MINUS):
            value = -value
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        found.append((m.group(0).strip(), value, decimals))
    return found


def _matches(value: float, decimals: int, source: float) -> bool:
    tolerance = 0.5 * 10**-decimals + 1e-9
    for candidate in (source, source * 100):
        if abs(abs(candidate) - abs(value)) <= tolerance:
            return True
    return False


def check_grounding(answer: str, tool_outputs: Iterable[Any]) -> GroundingReport:
    """Check that every number and date in ``answer`` appears in ``tool_outputs``.

    ``tool_outputs`` are the parsed JSON results the model saw.
    """
    sources = _Sources(set(), set())
    for output in tool_outputs:
        _collect(output, sources)

    checked = 0
    ungrounded: list[str] = []
    for m in _DATE.finditer(answer):
        checked += 1
        if "-".join(m.groups()) not in sources.dates:
            ungrounded.append(m.group(0))
    for written, value, decimals in _numbers(_DATE.sub(" ", answer)):
        checked += 1
        if not any(_matches(value, decimals, s) for s in sources.numbers):
            ungrounded.append(written)
    return GroundingReport(checked, tuple(ungrounded))
