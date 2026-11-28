"""The shape of an explanation, and the gate every model answer passes.

The model's final answer is constrained to ``Explanation.json_schema()``
(the adapter sends it as the output format), but a constraint on the
sampler is not a guarantee: a small local model can still stop mid-JSON,
leave a field empty or pad a list with filler. So every answer is parsed
and checked here, and a rejected one never reaches the user as if it
were valid.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

Sentence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=600)]


class Explanation(BaseModel):
    """What the user reads: why the signal is what it is, and what could prove it wrong."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    thesis: Sentence = Field(description="Why the signal points the way it does, from tool data.")
    risks: list[Sentence] = Field(
        min_length=1, max_length=5, description="What could make the position lose money."
    )
    invalidation: list[Sentence] = Field(
        min_length=1, max_length=3, description="Observable conditions that would void the signal."
    )
    stance: Literal["supports", "mixed", "contradicts"] = Field(
        description="Whether news and backtest evidence support the signal's direction."
    )

    @classmethod
    def json_schema(cls) -> dict[str, Any]:
        return cls.model_json_schema()


class ExplanationRejected(Exception):
    """The model's answer is not a valid explanation."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def parse_explanation(text: str) -> Explanation:
    """Parse and validate a model answer.

    Raises:
        ExplanationRejected: not JSON, wrong shape, or empty or duplicated points.
    """
    try:
        explanation = Explanation.model_validate_json(text.strip())
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in exc.errors()
        )
        raise ExplanationRejected(problems[:500]) from exc
    for name in ("risks", "invalidation"):
        items = [s.casefold() for s in getattr(explanation, name)]
        if len(set(items)) != len(items):
            raise ExplanationRejected(f"{name}: repeated items")
    return explanation
