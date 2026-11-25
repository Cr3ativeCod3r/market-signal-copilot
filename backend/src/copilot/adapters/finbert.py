"""FinBERT financial sentiment (ProsusAI/finbert, Hugging Face).

Runs locally on CPU, no API cost. Requires the optional ``ml`` extra
(``uv sync --extra ml``). Imports are lazy so the API process doesn't
need torch.
"""

from typing import Any, cast

from copilot.ports.sentiment import Label, SentimentScore

MODEL_ID = "ProsusAI/finbert"


def to_score(probabilities: dict[str, float]) -> SentimentScore:
    label = cast(Label, max(probabilities, key=probabilities.__getitem__))
    return SentimentScore(
        label=label,
        positive=probabilities["positive"],
        negative=probabilities["negative"],
        neutral=probabilities["neutral"],
    )


class FinbertTransformers:
    """PyTorch inference through ``transformers``."""

    name = "finbert"

    def __init__(self, model_id: str = MODEL_ID, batch_size: int = 32) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self._torch = torch
        self._tokenizer: Any = AutoTokenizer.from_pretrained(model_id)
        self._model: Any = AutoModelForSequenceClassification.from_pretrained(model_id).eval()
        self._labels: dict[int, str] = self._model.config.id2label
        self._batch_size = batch_size
        self.version = f"{model_id}@torch"

    def score(self, texts: list[str]) -> list[SentimentScore]:
        results: list[SentimentScore] = []
        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            encoded = self._tokenizer(
                batch, padding=True, truncation=True, max_length=256, return_tensors="pt"
            )
            with self._torch.no_grad():
                probs = self._torch.softmax(self._model(**encoded).logits, dim=-1).tolist()
            results += [to_score({self._labels[j]: p for j, p in enumerate(row)}) for row in probs]
        return results
