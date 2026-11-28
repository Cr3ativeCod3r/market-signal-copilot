import math
from collections import defaultdict

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from copilot.risk.constraints import UNKNOWN_SECTOR, apply_constraints

LIMITS = {"max_weight": 0.10, "max_sector": 0.25, "max_gross": 1.0}
EPS = 1e-12


def test_caps_a_single_position() -> None:
    assert apply_constraints({"AAPL": 0.3}, {"AAPL": "Tech"}, **LIMITS) == {"AAPL": 0.10}


def test_scales_a_crowded_sector_proportionally() -> None:
    weights = {"JPM": 0.10, "BAC": 0.10, "WFC": 0.10, "C": 0.10, "XOM": 0.05}
    sectors = {"JPM": "Fin", "BAC": "Fin", "WFC": "Fin", "C": "Fin", "XOM": "Energy"}
    result = apply_constraints(weights, sectors, **LIMITS)
    assert result["JPM"] == pytest.approx(0.0625)  # 0.40 -> 0.25, each scaled by 0.625
    assert math.fsum(result[s] for s in ("JPM", "BAC", "WFC", "C")) == pytest.approx(0.25)
    assert result["XOM"] == 0.05  # other sectors untouched


def test_unknown_sectors_share_one_capped_bucket() -> None:
    weights = {"OLD1": 0.10, "OLD2": 0.10, "OLD3": 0.10}
    result = apply_constraints(weights, {"OLD1": None}, **LIMITS)
    assert math.fsum(result.values()) == pytest.approx(LIMITS["max_sector"])


def test_scales_gross_exposure_to_the_cap() -> None:
    weights = {f"S{i}": 0.10 for i in range(20)}
    sectors = {f"S{i}": f"sector{i}" for i in range(20)}
    result = apply_constraints(weights, sectors, **LIMITS)
    assert math.fsum(result.values()) == pytest.approx(1.0)
    assert result["S0"] == pytest.approx(0.05)


def test_long_only_and_nan_safe() -> None:
    weights = {"A": -0.05, "B": math.nan, "C": math.inf, "D": 0.02}
    result = apply_constraints(weights, {}, **LIMITS)
    assert result == {"A": 0.0, "B": 0.0, "C": 0.0, "D": 0.02}


@pytest.mark.parametrize("name", sorted(LIMITS))
def test_rejects_non_positive_limits(name: str) -> None:
    with pytest.raises(ValueError, match=name):
        apply_constraints({"A": 0.1}, {}, **{**LIMITS, name: 0.0})


symbols = st.sampled_from([f"S{i}" for i in range(30)])
portfolios = st.dictionaries(
    symbols, st.floats(allow_nan=True, allow_infinity=True), min_size=0, max_size=30
)
sector_maps = st.dictionaries(symbols, st.one_of(st.none(), st.sampled_from("ABCDE")))
limits = st.fixed_dictionaries(
    {
        "max_weight": st.floats(min_value=0.01, max_value=1.0),
        "max_sector": st.floats(min_value=0.01, max_value=1.0),
        "max_gross": st.floats(min_value=0.1, max_value=2.0),
    }
)


@settings(max_examples=300, deadline=None)
@given(weights=portfolios, sectors=sector_maps, caps=limits)
def test_constraints_always_hold(
    weights: dict[str, float], sectors: dict[str, str | None], caps: dict[str, float]
) -> None:
    result = apply_constraints(weights, sectors, **caps)
    assert result.keys() == weights.keys()
    assert all(0 <= w <= caps["max_weight"] for w in result.values())
    totals: dict[str, float] = defaultdict(float)
    for symbol, weight in result.items():
        totals[sectors.get(symbol) or UNKNOWN_SECTOR] += weight
    assert all(t <= caps["max_sector"] + EPS for t in totals.values())
    assert math.fsum(result.values()) <= caps["max_gross"] + EPS


@settings(max_examples=300, deadline=None)
@given(weights=portfolios, sectors=sector_maps, caps=limits)
def test_never_raises_a_weight(
    weights: dict[str, float], sectors: dict[str, str | None], caps: dict[str, float]
) -> None:
    result = apply_constraints(weights, sectors, **caps)
    for symbol, weight in result.items():
        proposed = weights[symbol]
        assert weight == 0.0 or weight <= proposed
