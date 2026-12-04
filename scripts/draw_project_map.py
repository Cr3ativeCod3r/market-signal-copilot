"""Draw the project map shown at the top of the README.

Every figure on the map is quoted from a report in the repo: the backtest
(docs/results/backtest.md), model selection (docs/results/ml-research.md),
volatility (docs/results/volatility.md), FinBERT benchmark
(docs/perf/finbert.md) and grounding evaluation (docs/ml/grounding-eval.md).
Update the map here, never by editing the SVG.

Usage:
    python scripts/draw_project_map.py docs/img/project-map.svg
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 1280, 720
CARDS_X, CARD_GAP, CARD_W, CARD_H = 206, 16, 246, 128
ROW_Y = (128, 286, 444)
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
INK, MUTED, LINE = "#1f2328", "#57606a", "#d0d7de"


@dataclass(frozen=True)
class Outcome:
    """How a step turned out, with its colours and mark."""

    color: str
    background: str
    mark: str
    label: str


WORKED = Outcome("#1a7f37", "#dafbe1", "✓", "worked")
FAILED = Outcome("#cf222e", "#ffebe9", "✗", "failed")
PLANNED = Outcome(MUTED, "#eaeef2", "○", "planned")


@dataclass(frozen=True)
class Step:
    """One card: a milestone, what was tried and what came out."""

    milestone: str
    title: str
    tried: tuple[str, str]
    outcome: Outcome
    result: str


@dataclass(frozen=True)
class Phase:
    """One row of cards with its label on the left."""

    number: str
    name: tuple[str, str]
    question: str
    steps: tuple[Step, ...]


PHASES = (
    Phase(
        "1",
        ("Build the", "data system"),
        "Can the data be trusted?",
        (
            Step(
                "M0",
                "Foundation",
                ("Modular monolith, CI, Docker,", "every decision written as ADR"),
                WORKED,
                "19 ADRs, mypy --strict",
            ),
            Step(
                "M1",
                "Ingestion",
                ("5 free APIs: rate limits, retry,", "fallback, append-only raw log"),
                WORKED,
                "Crash mid-backfill: resumed",
            ),
            Step(
                "M2",
                "News sentiment",
                ("FinBERT scores headlines", "on a laptop CPU"),
                WORKED,
                "ONNX was 3x slower",
            ),
            Step(
                "M3",
                "Point-in-time features",
                ("Each value uses only data", "known at that moment"),
                WORKED,
                "Offline rebuild: identical",
            ),
        ),
    ),
    Phase(
        "2",
        ("Test the idea", ""),
        "Can it beat the market?",
        (
            Step(
                "M4",
                "Predict returns",
                ("ML vs a simple rule vs", "just holding SPY, after costs"),
                FAILED,
                "ML 9.6%/yr, SPY 13.4%/yr",
            ),
            Step(
                "M4",
                "Test the test",
                ("Is the bad result a bug?", "Leak future data on purpose"),
                WORKED,
                "No bug: a leak shows IR 16-47",
            ),
            Step(
                "M4",
                "Wider model search",
                ("6 variants, selection rule", "fixed before looking"),
                FAILED,
                "0 of 6 beat noise",
            ),
            Step(
                "M4",
                "Pivot: forecast risk",
                ("Returns are noise, volatility", "persists. Predict that instead"),
                WORKED,
                "QLIKE 0.515 vs 0.737 naive",
            ),
        ),
    ),
    Phase(
        "3",
        ("Ship what", "works"),
        "Make it usable",
        (
            Step(
                "M5",
                "Risk and sizing",
                ("Size, bad-day loss and stop", "on every signal"),
                WORKED,
                "DB rejects a signal w/o size",
            ),
            Step(
                "M6",
                "API + LLM explain",
                ("Local LLM may only quote", "numbers that tools returned"),
                WORKED,
                "11/12 fully grounded, 2.6 s",
            ),
            Step(
                "M7",
                "Web app",
                ("Plain words and an (i)", "next to every figure"),
                WORKED,
                "3 browser flows in CI",
            ),
            Step(
                "M8",
                "Load tests",
                ("p95/p99 under load,", "final measurements"),
                PLANNED,
                "Planned",
            ),
        ),
    ),
)


def text(
    x: float,
    y: float,
    content: str,
    size: int,
    fill: str = INK,
    *,
    bold: bool = False,
    anchor: str | None = None,
) -> str:
    """Return an SVG text element with the content escaped."""
    weight = ' font-weight="700"' if bold else ""
    align = f' text-anchor="{anchor}"' if anchor else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}"{weight}{align}>'
        f"{escape(content)}</text>"
    )


def rect(x: float, y: float, w: float, h: float, fill: str, rx: int = 0, extra: str = "") -> str:
    """Return an SVG rect element."""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{extra}/>'


def card(x: float, y: float, step: Step) -> list[str]:
    """Draw one step card: milestone pill, title, two lines tried, result bar."""
    outcome = step.outcome
    planned = outcome is PLANNED
    dash = ' stroke-dasharray="5 4"' if planned else ""
    return [
        rect(x, y, CARD_W, CARD_H, "#ffffff", 10, f' stroke="{LINE}"{dash}'),
        rect(x, y, 5, CARD_H, LINE if planned else outcome.color, 2),
        rect(x + 16, y + 14, 34, 20, "#eaeef2", 10),
        text(x + 33, y + 28, step.milestone, 12, MUTED, bold=True, anchor="middle"),
        text(x + 58, y + 30, step.title, 16, bold=True),
        text(x + 16, y + 56, step.tried[0], 13, MUTED),
        text(x + 16, y + 74, step.tried[1], 13, MUTED),
        rect(x + 12, y + CARD_H - 36, CARD_W - 24, 26, outcome.background, 6),
        text(
            x + 22, y + CARD_H - 18, f"{outcome.mark}  {step.result}", 13, outcome.color, bold=True
        ),
    ]


def phase_row(y: float, phase: Phase) -> list[str]:
    """Draw a phase label and its cards, joined by chevrons."""
    out = [
        f'<circle cx="58" cy="{y + 30}" r="18" fill="{INK}"/>',
        text(58, y + 36, phase.number, 17, "#ffffff", bold=True, anchor="middle"),
        text(40, y + 76, phase.name[0], 16, bold=True),
        text(40, y + 96, phase.name[1], 16, bold=True),
        text(40, y + 118, phase.question, 13, MUTED),
    ]
    for i, step in enumerate(phase.steps):
        x = CARDS_X + i * (CARD_W + CARD_GAP)
        out += card(x, y, step)
        if i < len(phase.steps) - 1:
            mid = y + CARD_H / 2
            out.append(
                f'<path d="M{x + CARD_W + 4} {mid - 5} l6 5 l-6 5" fill="none" '
                'stroke="#8c959f" stroke-width="2"/>'
            )
    return out


def verdict(y: float) -> list[str]:
    """Draw the two-part verdict band under the cards."""
    half = (WIDTH - 100) / 2
    right = 60 + half
    border = ' stroke="{}" stroke-opacity="0.35"'
    return [
        rect(40, y, half, 86, FAILED.background, 10, border.format(FAILED.color)),
        text(60, y + 34, "✗  Goal: beat the market. Not reached.", 18, FAILED.color, bold=True),
        text(60, y + 62, "Failed proof of concept: simply holding SPY earned more.", 14),
        rect(right, y, half, 86, WORKED.background, 10, border.format(WORKED.color)),
        text(right + 20, y + 34, "✓  What it proves", 18, WORKED.color, bold=True),
        text(
            right + 20,
            y + 62,
            "A data system that measures itself honestly and can be rebuilt.",
            14,
        ),
    ]


def legend(x: float) -> list[str]:
    """Draw the worked / failed / planned pills at the top right."""
    out: list[str] = []
    for outcome in (WORKED, FAILED, PLANNED):
        w = 38 + 8 * len(outcome.label)
        out.append(rect(x, 68, w, 26, outcome.background, 13))
        out.append(
            text(x + 12, 86, f"{outcome.mark} {outcome.label}", 14, outcome.color, bold=True)
        )
        x += w + 12
    return out


def draw() -> str:
    """Return the whole map as an SVG document."""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="{escape(FONT)}">',
        "<title>Project map: what was built, what was tested, what worked and what failed</title>",
        rect(0, 0, WIDTH, HEIGHT, "#f6f8fa", 16),
        text(40, 58, "Project map", 28, bold=True),
        text(
            40,
            90,
            "Each step: a question, a measurement, a decision recorded in an ADR.",
            16,
            MUTED,
        ),
        *legend(880),
    ]
    for y, phase in zip(ROW_Y, PHASES, strict=True):
        parts += phase_row(y, phase)
    parts += verdict(604)
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(draw(), encoding="utf-8")
