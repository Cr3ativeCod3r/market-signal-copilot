from datetime import date

import pandas as pd
import pytest

from copilot.signals.baseline import AVOID, LONG, NEUTRAL, baseline_signals, cross_sectional_z

D1, D2 = date(2025, 3, 3), date(2025, 3, 4)


def fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["AAA", "BBB", "CCC", "DDD", "AAA", "BBB"],
            "as_of_date": [D1, D1, D1, D1, D2, D2],
            "mom_12_1": [0.40, 0.10, -0.20, None, 0.0, 0.0],
            "sentiment": [0.5, 0.0, -0.6, 0.1, 0.2, 0.2],
            "ma_cross_50_200": [0.05, 0.02, -0.03, 0.01, 0.01, 0.01],
        }
    )


def test_deterministic_output_on_fixture() -> None:
    out = baseline_signals(fixture())

    assert out.equals(baseline_signals(fixture().iloc[::-1]))  # input order doesn't matter
    day1 = out[out["as_of_date"] == D1].set_index("symbol")
    assert day1["direction"].to_dict() == {
        "AAA": LONG,
        "BBB": NEUTRAL,
        "CCC": AVOID,
        "DDD": NEUTRAL,
    }
    # momentum z = (0.40 - 0.10) / std(0.4, 0.1, -0.2); sentiment z = 0.5 / std(0.5, 0, -0.6, 0.1)
    expected = 0.7 * 0.3 / 0.06**0.5 + 0.3 * 0.5 / 0.155**0.5
    assert day1.loc["AAA", "score"] == pytest.approx(expected)


def test_identical_stocks_get_no_opinion() -> None:
    out = baseline_signals(fixture())
    day2 = out[out["as_of_date"] == D2]
    assert (day2["score"] == 0).all()
    assert (day2["direction"] == NEUTRAL).all()


def test_downtrend_blocks_a_long() -> None:
    frame = fixture()
    frame.loc[0, "ma_cross_50_200"] = -0.01
    out = baseline_signals(frame).set_index(["as_of_date", "symbol"])
    assert out.loc[(D1, "AAA"), "direction"] == NEUTRAL


def test_z_scores_are_per_session_and_clipped() -> None:
    frame = pd.DataFrame(
        {"as_of_date": [D1] * 20 + [D2] * 2, "x": [0.0] * 19 + [100.0] + [1.0, 2.0]}
    )
    z = cross_sectional_z(frame, "x")
    assert z.iloc[19] == 3  # outlier clipped
    assert z.iloc[20:].tolist() == [-1, 1]
