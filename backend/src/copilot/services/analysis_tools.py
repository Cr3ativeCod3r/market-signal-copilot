"""Deterministic tools the explain LLM calls (CLAUDE.md rule 9).

The model never computes a number. Every figure it may mention comes
from one of these tools, read from our database (no network on the
request path, rule 4). Each tool has:

- a closed input schema (Pydantic, ``extra="forbid"``) that is also the
  JSON Schema the model sees, so a malformed call is caught before any
  query runs;
- a typed output model. Aggregates (article counts, mean sentiment) are
  computed here, not left to the model. Floats are rounded so the model
  can quote them exactly, which the grounding check relies on.

``run_tool`` turns a model's call into a ``ToolResult``. Expected
failures (bad input, unknown symbol, no data yet) come back as error
results the model can read and explain; anything else is a bug and
propagates.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from copilot.domain.calendar import NyseCalendar
from copilot.domain.errors import DomainError, NotFoundError
from copilot.domain.freshness import FreshnessStatus, freshness
from copilot.ports.clock import Clock
from copilot.ports.llm import ToolCall, ToolResult, ToolSpec
from copilot.repositories.backtests import BacktestRepository
from copilot.repositories.dashboard import DashboardReader
from copilot.repositories.instruments import InstrumentRepository
from copilot.repositories.news import NewsReader

DIGITS = 4
"""Decimals kept for ratios handed to the model."""
PRICE_DIGITS = 2


def _r(value: Any, digits: int = DIGITS) -> float | None:
    return None if value is None else round(float(value), digits)


@dataclass(frozen=True, slots=True)
class ToolContext:
    """What every tool may read. Fixed per request, never chosen by the model."""

    session: AsyncSession
    clock: Clock
    calendar: NyseCalendar
    signal_model: str
    sentiment_model: str
    news_days: int
    max_headlines: int


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SymbolInput(_Input):
    symbol: str = Field(
        pattern=r"^[A-Za-z][A-Za-z.\-]{0,9}$", description="US ticker, e.g. AAPL or BRK.B."
    )

    def normalized(self) -> str:
        return self.symbol.upper()


class NewsInput(SymbolInput):
    days: int | None = Field(
        default=None, ge=1, le=30, description="Look-back in calendar days; omit for the default."
    )


class BacktestInput(_Input):
    strategy: Literal["lgbm", "baseline"] = Field(
        default="lgbm", description="Which strategy's latest backtest to read."
    )
    run_id: int | None = Field(
        default=None, ge=1, description="A specific backtest run; overrides strategy."
    )


class SignalFacts(BaseModel):
    symbol: str
    name: str
    sector: str | None
    as_of_date: date
    model_version: str
    signal_status: FreshnessStatus = Field(
        description="fresh, delayed (1 session) or stale: an old signal must be said to be old."
    )
    signal_sessions_behind: int | None = Field(description="Closed NYSE sessions since as_of_date.")
    direction: Literal["long", "neutral", "avoid"]
    score: float
    prob: float | None = Field(description="Calibrated probability of beating the benchmark.")
    incomplete: bool = Field(description="Some inputs (prices, news, macro) were missing.")
    last_close: float | None = Field(description="Newest close, which may postdate the signal.")
    last_bar_date: date | None
    momentum_12_1: float | None
    rsi_14: float | None
    volatility_21d: float | None
    news_sentiment: float | None


class RiskFacts(BaseModel):
    symbol: str
    as_of_date: date = Field(description="Session the risk numbers were computed for.")
    signal_status: FreshnessStatus
    signal_sessions_behind: int | None
    last_close: float | None = Field(description="Newest close, which may postdate as_of_date.")
    last_bar_date: date | None
    weight: float | None = Field(description="Suggested fraction of capital after all limits.")
    vol_forecast: float | None = Field(description="Annualized volatility forecast.")
    vol_source: str | None
    var_confidence: float | None
    var_1d: float | None = Field(description="One-day historical VaR as a loss fraction.")
    cvar_1d: float | None = Field(description="Mean loss on days beyond VaR.")
    stop_price: float | None
    stop_distance: float | None
    drawdown_at_stop: float | None = Field(description="Portfolio share lost if stopped out.")


class HeadlineFacts(BaseModel):
    title: str
    publisher: str | None
    published_at: datetime
    label: str
    sentiment: float


class NewsFacts(BaseModel):
    symbol: str
    since: datetime
    as_of: datetime
    article_count: int
    positive_count: int
    negative_count: int
    neutral_count: int
    mean_sentiment: float | None
    headlines: list[HeadlineFacts] = Field(description="Newest first, capped.")


class BacktestFacts(BaseModel):
    run_id: int
    strategy: str
    snapshot_id: str
    code_version: str
    out_of_sample_start: str | None
    out_of_sample_end: str | None
    benchmark_symbol: str | None
    strategy_after_costs: dict[str, float | int | None]
    benchmark: dict[str, float | int | None]
    excess_cagr: float | None
    information_ratio: float | None
    rank_ic: float | None


async def _signal_row(ctx: ToolContext, symbol: str) -> dict[str, Any]:
    """The newest signal row, with its staleness: a signal is only as good as its date."""
    row = await DashboardReader(ctx.session).latest_for_symbol(symbol, ctx.signal_model)
    if row is None:
        raise NotFoundError(f"No signal for {symbol} from model {ctx.signal_model}.")
    f = freshness(row["as_of_date"], ctx.clock.now(), ctx.calendar)
    return row | {"signal_status": f.status, "signal_sessions_behind": f.sessions_behind}


async def get_signal(ctx: ToolContext, args: SymbolInput) -> SignalFacts:
    r = await _signal_row(ctx, args.normalized())
    return SignalFacts(
        symbol=r["symbol"],
        name=r["name"],
        sector=r["sector"],
        as_of_date=r["as_of_date"],
        model_version=r["model_version"],
        signal_status=r["signal_status"],
        signal_sessions_behind=r["signal_sessions_behind"],
        direction=r["direction"],
        score=round(float(r["score"]), DIGITS),
        prob=_r(r["prob"]),
        incomplete=r["incomplete"],
        last_close=_r(r["last_close"], PRICE_DIGITS),
        last_bar_date=r["last_bar_date"],
        momentum_12_1=_r(r["mom_12_1"]),
        rsi_14=_r(r["rsi_14"], PRICE_DIGITS),
        volatility_21d=_r(r["vol_21d"]),
        news_sentiment=_r(r["sentiment"]),
    )


async def get_risk(ctx: ToolContext, args: SymbolInput) -> RiskFacts:
    r = await _signal_row(ctx, args.normalized())
    return RiskFacts(
        symbol=r["symbol"],
        as_of_date=r["as_of_date"],
        signal_status=r["signal_status"],
        signal_sessions_behind=r["signal_sessions_behind"],
        last_close=_r(r["last_close"], PRICE_DIGITS),
        last_bar_date=r["last_bar_date"],
        weight=_r(r["weight"]),
        vol_forecast=_r(r["vol_forecast"]),
        vol_source=r["vol_source"],
        var_confidence=_r(r["var_confidence"], PRICE_DIGITS),
        var_1d=_r(r["var"]),
        cvar_1d=_r(r["cvar"]),
        stop_price=_r(r["stop_price"], PRICE_DIGITS),
        stop_distance=_r(r["stop_distance"]),
        drawdown_at_stop=_r(r["drawdown_at_stop"]),
    )


async def get_news(ctx: ToolContext, args: NewsInput) -> NewsFacts:
    symbol = args.normalized()
    if await InstrumentRepository(ctx.session).get(symbol) is None:
        raise NotFoundError(f"Unknown symbol {symbol}.")
    as_of = ctx.clock.now()
    since = as_of - timedelta(days=args.days or ctx.news_days)
    found = await NewsReader(ctx.session).headlines_as_of(symbol, since, as_of, ctx.sentiment_model)
    labels = [h.label for h in found]
    return NewsFacts(
        symbol=symbol,
        since=since,
        as_of=as_of,
        article_count=len(found),
        positive_count=labels.count("positive"),
        negative_count=labels.count("negative"),
        neutral_count=labels.count("neutral"),
        mean_sentiment=_r(sum(h.score for h in found) / len(found)) if found else None,
        headlines=[
            HeadlineFacts(
                title=h.title,
                publisher=h.publisher,
                published_at=h.published_at,
                label=h.label,
                sentiment=round(h.score, DIGITS),
            )
            for h in found[: ctx.max_headlines]
        ],
    )


def _metrics(raw: Any) -> dict[str, float | int | None]:
    """Numeric metrics only; counts stay integers, ratios are rounded."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float | int | None] = {}
    for k, v in raw.items():
        if isinstance(v, bool) or not (v is None or isinstance(v, int | float)):
            continue
        out[k] = v if isinstance(v, int) else _r(v)
    return out


async def get_backtest(ctx: ToolContext, args: BacktestInput) -> BacktestFacts:
    repo = BacktestRepository(ctx.session)
    if args.run_id is not None:
        run = await repo.get(args.run_id)
        if run is None:
            raise NotFoundError(f"No backtest run {args.run_id}.")
    else:
        run = await repo.latest(args.strategy)
        if run is None:
            raise NotFoundError(f"No backtest of strategy {args.strategy} has been run yet.")
    m = run.metrics
    return BacktestFacts(
        run_id=run.id,
        strategy=str(run.config.get("strategy", "")),
        snapshot_id=run.snapshot_id,
        code_version=run.code_version,
        out_of_sample_start=m.get("oos_start"),
        out_of_sample_end=m.get("oos_end"),
        benchmark_symbol=m.get("benchmark_symbol"),
        strategy_after_costs=_metrics(m.get("strategy")),
        benchmark=_metrics(m.get("benchmark")),
        excess_cagr=_r(m.get("excess_cagr")),
        information_ratio=_r(m.get("information_ratio")),
        rank_ic=_r(m.get("rank_ic")),
    )


@dataclass(frozen=True, slots=True)
class Tool:
    spec: ToolSpec
    input_model: type[_Input]
    handler: Callable[[ToolContext, Any], Awaitable[BaseModel]]


def _tool(
    name: str,
    description: str,
    input_model: type[_Input],
    handler: Callable[[ToolContext, Any], Awaitable[BaseModel]],
) -> Tool:
    return Tool(ToolSpec(name, description, input_model.model_json_schema()), input_model, handler)


TOOLS: dict[str, Tool] = {
    t.spec.name: t
    for t in (
        _tool(
            "get_signal",
            "Latest signal for a ticker: direction, score, calibrated probability and the "
            "features behind it (momentum, RSI, volatility, news sentiment).",
            SymbolInput,
            get_signal,
        ),
        _tool(
            "get_risk",
            "Risk and position size for a ticker's latest signal: suggested weight, "
            "volatility forecast, one-day VaR and CVaR, ATR stop and drawdown at the stop.",
            SymbolInput,
            get_risk,
        ),
        _tool(
            "get_news",
            "Recent news about a ticker with FinBERT sentiment: counts, mean sentiment "
            "and the newest headlines.",
            NewsInput,
            get_news,
        ),
        _tool(
            "get_backtest",
            "Out-of-sample backtest after transaction costs, next to buy-and-hold of the "
            "benchmark: the latest run of a strategy, or one run by id.",
            BacktestInput,
            get_backtest,
        ),
    )
}


def tool_specs() -> list[ToolSpec]:
    return [t.spec for t in TOOLS.values()]


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    result: ToolResult
    """What goes back to the model."""
    data: BaseModel | None
    """The typed output, kept for the grounding check; None on error."""


def _error(call: ToolCall, message: str) -> ToolOutcome:
    return ToolOutcome(ToolResult(call.id, message, is_error=True), None)


async def run_tool(ctx: ToolContext, call: ToolCall) -> ToolOutcome:
    """Validate and run one tool call. Expected failures become error results."""
    tool = TOOLS.get(call.name)
    if tool is None:
        return _error(call, f"Unknown tool {call.name!r}. Available: {', '.join(TOOLS)}.")
    try:
        args = tool.input_model.model_validate(call.input)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        return _error(call, f"Invalid input for {call.name}: {problems}")
    try:
        data = await tool.handler(ctx, args)
    except DomainError as exc:
        return _error(call, exc.detail)
    return ToolOutcome(ToolResult(call.id, data.model_dump_json()), data)
