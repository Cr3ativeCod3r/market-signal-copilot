import json
from typing import Any

import pytest

from copilot.services.explanation import Explanation, ExplanationRejected, parse_explanation

VALID: dict[str, Any] = {
    "thesis": "Momentum of 0.1412 is positive but the signal is neutral at score 0.2345.",
    "risks": ["One-day VaR is 0.0321 of the position at 95% confidence."],
    "invalidation": ["A close below the ATR stop at 260.64 voids the setup."],
    "stance": "mixed",
}


def test_valid_answer_parses() -> None:
    explanation = parse_explanation("  " + json.dumps(VALID) + "\n")

    assert explanation.stance == "mixed"
    assert explanation.risks == (VALID["risks"])


def test_schema_sent_to_the_model_is_closed_and_complete() -> None:
    schema = Explanation.json_schema()

    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"thesis", "risks", "invalidation", "stance"}


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ('{"thesis": "cut off mid', "Invalid JSON"),
        (json.dumps({**VALID, "price_target": 400}), "price_target"),
        (json.dumps({k: v for k, v in VALID.items() if k != "risks"}), "risks"),
        (json.dumps({**VALID, "risks": []}), "risks"),
        (json.dumps({**VALID, "thesis": "Buy."}), "thesis"),
        (json.dumps({**VALID, "stance": "bullish"}), "stance"),
        (json.dumps({**VALID, "risks": ["Volatility is high today."] * 2}), "repeated"),
        ("Sure! Here is the explanation you asked for.", "Invalid JSON"),
    ],
)
def test_invalid_answers_are_rejected(answer: str, reason: str) -> None:
    with pytest.raises(ExplanationRejected, match=reason):
        parse_explanation(answer)
