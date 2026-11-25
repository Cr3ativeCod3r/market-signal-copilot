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


SENTENCES = [
    "Net income rose 25% and the board approved a larger buyback.",
    "The firm missed estimates and cut its dividend.",
    "The annual meeting will be held on May 5.",
    "Regulators opened an investigation into the bank's lending practices.",
    "Shares jumped after the merger was approved.",
]


@pytest.mark.ml
def test_onnx_export_matches_pytorch(tmp_path_factory: pytest.TempPathFactory) -> None:
    pytest.importorskip("onnxruntime")
    from copilot.adapters.finbert import FinbertOnnx, FinbertTransformers, export_onnx

    directory = tmp_path_factory.mktemp("finbert")
    export_onnx(str(directory))

    torch_scores = FinbertTransformers().score(SENTENCES)
    onnx_scores = FinbertOnnx(str(directory)).score(SENTENCES)

    assert [s.label for s in onnx_scores] == [s.label for s in torch_scores]
    for a, b in zip(onnx_scores, torch_scores, strict=True):
        assert a.score == pytest.approx(b.score, abs=1e-4)
