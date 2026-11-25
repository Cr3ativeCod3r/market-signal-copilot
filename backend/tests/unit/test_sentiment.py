import pytest

from copilot.adapters.finbert import to_score


def test_score_is_positive_minus_negative() -> None:
    score = to_score({"positive": 0.7, "negative": 0.1, "neutral": 0.2})

    assert score.label == "positive"
    assert score.score == pytest.approx(0.6)


@pytest.mark.ml
def test_finbert_reads_financial_tone() -> None:
    pytest.importorskip("torch")
    from copilot.adapters.finbert import FinbertTransformers

    model = FinbertTransformers()
    good, bad = model.score(
        [
            "The company reported record profits and raised its full-year guidance.",
            "The company warned of a sharp drop in revenue and announced layoffs.",
        ]
    )

    assert good.label == "positive"
    assert bad.label == "negative"
