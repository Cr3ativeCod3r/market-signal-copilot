"""Sentiment model port."""

from dataclasses import dataclass
from typing import Literal, Protocol

Label = Literal["positive", "negative", "neutral"]


@dataclass(frozen=True, slots=True)
class SentimentScore:
    label: Label
    positive: float
    negative: float
    neutral: float

    @property
    def score(self) -> float:
        """Signed sentiment in [-1, 1]: P(positive) - P(negative)."""
        return self.positive - self.negative


class SentimentModel(Protocol):
    name: str
    version: str
    """Changes whenever predictions could change (model id + revision + runtime)."""

    def score(self, texts: list[str]) -> list[SentimentScore]:
        """CPU-bound and synchronous. Call it from a worker thread."""
        ...
