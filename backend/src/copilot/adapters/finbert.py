"""FinBERT financial sentiment (ProsusAI/finbert, Hugging Face).

Runs locally on CPU, no API cost. Requires the optional ``ml`` extra
(``uv sync --extra ml``). Imports are lazy so the API process doesn't
need torch.
"""

from typing import Any, cast

from copilot.ports.sentiment import Label, SentimentScore

MODEL_ID = "ProsusAI/finbert"
INPUTS = ("input_ids", "attention_mask", "token_type_ids")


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


def export_onnx(target_dir: str, model_id: str = MODEL_ID) -> str:
    """Export FinBERT to ONNX (plus tokenizer files). Returns the model path."""
    from pathlib import Path

    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    out = Path(target_dir)
    out.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = AutoModelForSequenceClassification.from_pretrained(model_id).eval()
    tokenizer.save_pretrained(out)
    model.config.save_pretrained(out)
    sample = tokenizer(["sample text"], return_tensors="pt")
    path = out / "model.onnx"
    torch.onnx.export(
        model,
        tuple(sample[name] for name in INPUTS),
        str(path),
        input_names=list(INPUTS),
        output_names=["logits"],
        dynamic_axes={
            name: {0: "batch", 1: "seq"}
            for name in ("input_ids", "attention_mask", "token_type_ids")
        }
        | {"logits": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    return str(path)


class FinbertOnnx:
    """ONNX Runtime inference: same predictions, no torch at runtime."""

    name = "finbert"

    def __init__(self, model_dir: str, batch_size: int = 32) -> None:
        import json
        from pathlib import Path

        import numpy as np
        import onnxruntime as ort
        from transformers import AutoTokenizer

        self._np = np
        directory = Path(model_dir)
        self._session: Any = ort.InferenceSession(
            str(directory / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self._tokenizer: Any = AutoTokenizer.from_pretrained(directory)
        config = json.loads((directory / "config.json").read_text())
        self._labels = {int(k): v for k, v in config["id2label"].items()}
        self._batch_size = batch_size
        self.version = f"{config.get('_name_or_path') or MODEL_ID}@onnx"

    def score(self, texts: list[str]) -> list[SentimentScore]:
        np = self._np
        results: list[SentimentScore] = []
        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            encoded = self._tokenizer(
                batch, padding=True, truncation=True, max_length=256, return_tensors="np"
            )
            inputs = {
                k: encoded[k].astype(np.int64)
                for k in ("input_ids", "attention_mask", "token_type_ids")
            }
            logits = self._session.run(["logits"], inputs)[0]
            exp = np.exp(logits - logits.max(axis=1, keepdims=True))
            probs = exp / exp.sum(axis=1, keepdims=True)
            results += [
                to_score({self._labels[j]: float(p) for j, p in enumerate(row)}) for row in probs
            ]
        return results
