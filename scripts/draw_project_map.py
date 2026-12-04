"""Draw the project map shown at the top of the README.

A vertical timeline, read top to bottom: one short line per step and its
outcome. Every figure is quoted from a report in the repo: the backtest
(docs/results/backtest.md), model selection (docs/results/ml-research.md),
volatility (docs/results/volatility.md) and grounding evaluation
(docs/ml/grounding-eval.md). Update the map here, never by editing the SVG.

Usage:
    python scripts/draw_project_map.py docs/img/project-timeline.svg
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

WIDTH = 760
PAD = 40
LINE_X = 64
TEXT_X = 98
ROW_H = 52
PHASE_H = 58
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
INK, MUTED, RAIL = "#1f2328", "#57606a", "#d0d7de"


@dataclass(frozen=True)
class Outcome:
    """How a step turned out: colours and the mark in its dot."""

    color: str
    background: str
    mark: str


WORKED = Outcome("#1a7f37", "#dafbe1", "✓")
FAILED = Outcome("#cf222e", "#ffebe9", "✗")
PLANNED = Outcome("#8c959f", "#f6f8fa", "")


@dataclass(frozen=True)
class Step:
    """One row: what was tried and, in a few words, what came out."""

    title: str
    result: str
    outcome: Outcome


PHASES: tuple[tuple[str, tuple[Step, ...]], ...] = (
    (
        "1 · BUILD THE DATA SYSTEM",
        (
            Step("Reliable data from free APIs", "survives limits and crashes", WORKED),
            Step("News sentiment with FinBERT", "runs on a laptop", WORKED),
            Step("No peeking into the future", "rebuilds identically", WORKED),
        ),
    ),
    (
        "2 · TEST THE IDEA",
        (
            Step("Beat the market with ML", "9.6% vs SPY 13.4% a year", FAILED),
            Step("Is the test itself broken?", "no, the loss is real", WORKED),
            Step("Try 6 more models", "none beat luck", FAILED),
            Step("Pivot: predict risk instead", "clearly better", WORKED),
        ),
    ),
    (
        "3 · SHIP WHAT WORKS",
        (
            Step("Position size and risk per stock", "on every signal", WORKED),
            Step("AI explains, no made-up numbers", "11 of 12 grounded", WORKED),
            Step("Web app for non-traders", "plain words", WORKED),
            Step("Load tests", "planned", PLANNED),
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
    weight: int = 400,
    anchor: str = "start",
    spacing: float = 0,
) -> str:
    """Return an SVG text element with the content escaped."""
    extra = f' letter-spacing="{spacing}"' if spacing else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}"{extra}>{escape(content)}</text>'
    )


def dot(y: float, outcome: Outcome) -> list[str]:
    """Draw the step marker on the rail."""
    if outcome is PLANNED:
        return [
            f'<circle cx="{LINE_X}" cy="{y}" r="11" fill="#ffffff" stroke="{outcome.color}" '
            'stroke-width="2" stroke-dasharray="3 3"/>'
        ]
    return [
        f'<circle cx="{LINE_X}" cy="{y}" r="13" fill="{outcome.color}"/>',
        text(LINE_X, y + 5, outcome.mark, 15, "#ffffff", weight=700, anchor="middle"),
    ]


def draw() -> str:
    """Return the whole map as an SVG document."""
    body: list[str] = [
        text(PAD, 56, "How the project went", 26, weight=700),
        text(PAD, 84, "Read top to bottom. Green worked, red failed.", 16, MUTED),
    ]
    y = 120.0
    rail_top = y
    for label, steps in PHASES:
        body.append(text(TEXT_X, y + 30, label, 13, MUTED, weight=700, spacing=1.2))
        y += PHASE_H
        for step in steps:
            muted = step.outcome is PLANNED
            body += dot(y, step.outcome)
            body.append(text(TEXT_X, y + 6, step.title, 18, MUTED if muted else INK, weight=600))
            body.append(
                text(
                    WIDTH - PAD,
                    y + 6,
                    step.result,
                    16,
                    step.outcome.color,
                    weight=600,
                    anchor="end",
                )
            )
            y += ROW_H
    rail_bottom = y - ROW_H

    # Verdict: two boxes, the failed goal first because that is the headline.
    vy = y + 8
    box_w = (WIDTH - 2 * PAD - 16) / 2
    verdicts = (
        (FAILED, "Beat the market?", "No. Holding SPY earned more."),
        (WORKED, "Honest data system?", "Yes. It measures itself."),
    )
    for i, (outcome, head, sub) in enumerate(verdicts):
        x = PAD + i * (box_w + 16)
        body.append(
            f'<rect x="{x}" y="{vy}" width="{box_w}" height="84" rx="12" '
            f'fill="{outcome.background}" stroke="{outcome.color}" stroke-opacity="0.4"/>'
        )
        body.append(text(x + 20, vy + 36, f"{outcome.mark}  {head}", 19, outcome.color, weight=700))
        body.append(text(x + 20, vy + 62, sub, 15, INK))
    height = int(vy + 84 + PAD)

    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" font-family="{escape(FONT)}">',
        "<title>How the project went: what worked and what failed, step by step</title>",
        f'<rect width="{WIDTH}" height="{height}" rx="16" fill="#ffffff" stroke="{RAIL}"/>',
        f'<line x1="{LINE_X}" y1="{rail_top + 20}" x2="{LINE_X}" y2="{rail_bottom}" '
        f'stroke="{RAIL}" stroke-width="3"/>',
    ]
    return "\n".join([*head, *body, "</svg>"]) + "\n"


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(draw(), encoding="utf-8")
