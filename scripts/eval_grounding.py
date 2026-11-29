"""Evaluate /explain answers: valid output, grounding rate, latency.

Runs the explain service end to end (real analysis tools on the local
database) for a fixed set of cases and writes docs/ml/grounding-eval.md.

    cd backend
    uv run python ../scripts/eval_grounding.py --llm fake            # pipeline check
    uv run python ../scripts/eval_grounding.py --llm ollama --write  # real model

``--llm fake`` scripts the model: it calls the tools and answers with
numbers taken from their real outputs, except every fourth case, which
adds an invented number. It proves the harness and the grounding check
work (they must flag exactly those cases) and needs no model. ``--llm
ollama`` uses the configured local model; that is the measurement.

Cases are chosen from the newest signal session with a fixed seed, so a
rerun on the same database asks the same questions.
"""

import argparse
import asyncio
import json
import platform
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from copilot.adapters.fake_llm import FakeLLM
from copilot.adapters.ollama import build_ollama
from copilot.domain.calendar import NyseCalendar
from copilot.infra.clock import SystemClock
from copilot.infra.db import create_engine, create_session_factory
from copilot.infra.settings import Settings, get_settings
from copilot.infra.tables import signal_dashboard
from copilot.ports.llm import AssistantTurn, LLMProvider, ToolCall
from copilot.services.analysis_tools import ToolContext, run_tool
from copilot.services.explain import Completed, Explainer, Failed, Token, ToolUsed

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs" / "ml" / "grounding-eval.md"
QUESTIONS = [
    None,  # the default question
    "What could make this signal wrong?",
    "How risky would a position be, and what does the news say?",
]
INVENTED = 123.45


@dataclass
class CaseResult:
    symbol: str
    question: str | None
    outcome: str = "error"
    grounded: bool | None = None
    checked: int = 0
    ungrounded: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    model_tools: list[str] = field(default_factory=list)
    retried: bool = False
    ttft: float | None = None
    seconds: float = 0.0
    expected_flag: bool = False


async def pick_cases(settings: Settings, n: int) -> list[tuple[str, str | None]]:
    engine = create_engine(settings)
    async with create_session_factory(engine)() as s:
        latest = (
            await s.execute(
                select(signal_dashboard.c.as_of_date)
                .where(signal_dashboard.c.model_version == settings.explain_signal_model)
                .order_by(signal_dashboard.c.as_of_date.desc())
                .limit(1)
            )
        ).scalar_one()
        symbols = sorted(
            (
                await s.execute(
                    select(signal_dashboard.c.symbol).where(
                        signal_dashboard.c.model_version == settings.explain_signal_model,
                        signal_dashboard.c.as_of_date == latest,
                    )
                )
            ).scalars()
        )
    await engine.dispose()
    chosen = sorted(random.Random(0).sample(symbols, min(n, len(symbols))))
    return [(sym, QUESTIONS[i % len(QUESTIONS)]) for i, sym in enumerate(chosen)]


async def scripted_llm(ctx: ToolContext, symbol: str, invent: bool) -> FakeLLM:
    """A fake model that quotes real tool values (and one invented number if asked)."""
    names = ("get_signal", "get_risk", "get_news")
    outputs = {}
    for name in names:
        outcome = await run_tool(ctx, ToolCall("x", name, {"symbol": symbol}))
        outputs[name] = json.loads(outcome.result.content) if not outcome.result.is_error else {}
    sig, risk = outputs["get_signal"], outputs["get_risk"]
    thesis = (
        f"The {sig.get('model_version')} signal for {symbol} is {sig.get('direction')} "
        f"with score {sig.get('score')}, as of {sig.get('as_of_date')}."
    )
    if invent:
        thesis += f" A fair price would be {INVENTED}."
    answer = {
        "thesis": thesis,
        "risks": [f"One-day VaR is {risk.get('var_1d')} of the position value."],
        "invalidation": [f"A close below the stop at {risk.get('stop_price')} voids it."],
        "stance": "mixed",
    }
    news = (ToolCall("call_0", "get_news", {"symbol": symbol}),)
    return FakeLLM(
        [
            AssistantTurn("", news, "tool_use"),
            AssistantTurn(json.dumps(answer), (), "end_turn"),
        ]
    )


async def run_case(
    settings: Settings, llm: LLMProvider | None, symbol: str, question: str | None, invent: bool
) -> CaseResult:
    engine = create_engine(settings)
    result = CaseResult(symbol, question, expected_flag=invent)
    async with create_session_factory(engine)() as session:
        ctx = ToolContext(
            session=session,
            clock=SystemClock(),
            calendar=NyseCalendar(),
            signal_model=settings.explain_signal_model,
            sentiment_model=settings.sentiment_model_version,
            news_days=settings.explain_news_days,
            max_headlines=settings.explain_max_headlines,
        )
        model = llm or await scripted_llm(ctx, symbol, invent)
        explainer = Explainer(
            model,
            max_tool_rounds=settings.explain_max_tool_rounds,
            gather_max_tokens=settings.explain_gather_max_tokens,
        )
        started = time.perf_counter()
        async for event in explainer.explain(ctx, symbol, question):
            if isinstance(event, Token) and result.ttft is None:
                result.ttft = time.perf_counter() - started
            elif isinstance(event, ToolUsed):
                result.tools.append(event.name)
                if not event.by_service:
                    result.model_tools.append(event.name)
            elif isinstance(event, Completed):
                result.outcome = "completed"
                result.grounded = event.grounding.grounded
                result.checked = event.grounding.checked
                result.ungrounded = list(event.grounding.ungrounded)
            elif isinstance(event, Failed):
                result.outcome = event.code
            elif type(event).__name__ == "Retrying":
                result.retried = True
        result.seconds = time.perf_counter() - started
    await engine.dispose()
    return result


def pct(values: list[bool]) -> str:
    return (
        f"{100 * sum(values) / len(values):.0f}% ({sum(values)}/{len(values)})" if values else "n/a"
    )


def quantile(values: list[float], q: float) -> str:
    if not values:
        return "n/a"
    ordered = sorted(values)
    return f"{ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]:.1f} s"


def report(results: list[CaseResult], mode: str, model: str) -> str:
    completed = [r for r in results if r.outcome == "completed"]
    numbers = sum(r.checked for r in completed)
    ungrounded = sum(len(r.ungrounded) for r in completed)
    ttfts = [r.ttft for r in results if r.ttft is not None]
    totals = [r.seconds for r in results]
    lines = [
        "# Grounding evaluation: /explain",
        "",
        f"Generated by `scripts/eval_grounding.py --llm {mode}` on "
        f"{datetime.now(UTC).date().isoformat()}. Do not edit by hand.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Model | `{model}` |",
        f"| Machine | {platform.machine()} {platform.system()} {platform.release()} |",
        f"| Cases | {len(results)} |",
        f"| Valid explanation (schema) | {pct([r.outcome == 'completed' for r in results])} |",
        f"| Needed a repair attempt | {pct([r.retried for r in results])} |",
        f"| Fully grounded answers | {pct([bool(r.grounded) for r in completed])} |",
        f"| Numbers grounded | {numbers - ungrounded}/{numbers}"
        + (f" ({100 * (numbers - ungrounded) / numbers:.1f}%)" if numbers else "")
        + " |",
        f"| Model asked for news or a backtest | {pct([bool(r.model_tools) for r in results])} |",
        f"| Time to first token p50 / p95 | {quantile(ttfts, 0.5)} / {quantile(ttfts, 0.95)} |",
        f"| Total time p50 / p95 | {quantile(totals, 0.5)} / {quantile(totals, 0.95)} |",
    ]
    if mode == "fake":
        flagged = [r for r in completed if r.expected_flag]
        caught = sum(1 for r in flagged if str(INVENTED) in r.ungrounded)
        false_alarms = sum(1 for r in completed if not r.expected_flag and not r.grounded)
        lines.append(f"| Invented numbers caught | {caught}/{len(flagged)} |")
        lines.append(f"| False alarms on grounded answers | {false_alarms} |")
    lines += [
        "",
        "| Symbol | Question | Outcome | Grounded | Ungrounded numbers | Model's tools"
        " | TTFT | Total |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.symbol} | {r.question or '(default)'} | {r.outcome} | "
            f"{'' if r.grounded is None else ('yes' if r.grounded else 'no')} | "
            f"{', '.join(r.ungrounded)} | {', '.join(r.model_tools)} | "
            f"{'' if r.ttft is None else f'{r.ttft:.1f} s'} | {r.seconds:.1f} s |"
        )
    lines += [
        "",
        "How to read it: *grounded* means every number and date in the answer was",
        "found in a tool result the model saw (see `copilot/domain/grounding.py`). It",
        "says the model did not invent a figure, not that each sentence uses the right",
        "one. get_signal and get_risk are read by the service for every case; the",
        "tools column lists what the model asked for on top. TTFT is measured to",
        "the first answer token.",
    ]
    if mode == "fake":
        lines += [
            "",
            "**This is the scripted-model run.** It checks the harness and the grounding",
            "check, not a language model. Run `--llm ollama` for the measurement.",
        ]
    return "\n".join(lines) + "\n"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--llm", choices=["fake", "ollama"], default="fake")
    parser.add_argument("--cases", type=int, default=12)
    parser.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(REPO)}")
    args = parser.parse_args()

    settings = get_settings()
    llm: LLMProvider | None = None
    model = "scripted fake"
    if args.llm == "ollama":
        llm = build_ollama(
            settings.llm_base_url,
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            context_tokens=settings.llm_context_tokens,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout_seconds,
            think=settings.llm_think,
        )
        model = f"{settings.llm_model} via Ollama (think={settings.llm_think})"

    results = []
    for i, (symbol, question) in enumerate(await pick_cases(settings, args.cases)):
        result = await run_case(
            settings, llm, symbol, question, invent=args.llm == "fake" and i % 4 == 3
        )
        print(
            f"{symbol:6} {result.outcome:10} grounded={result.grounded} "
            f"ungrounded={result.ungrounded} {result.seconds:.1f}s",
            flush=True,
        )
        results.append(result)

    text = report(results, args.llm, model)
    print(text)
    if args.write:
        OUT.write_text(text)
        print(f"wrote {OUT.relative_to(REPO)}")
    if llm is not None:
        close = getattr(llm, "aclose", None)
        if close is not None:
            await close()


if __name__ == "__main__":
    asyncio.run(main())
