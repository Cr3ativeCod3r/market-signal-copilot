# ADR-018: LLM explanations: a free local model, numbers only from tools

- Status: accepted
- Date: 2026-11-28
- DDIA reference: ch. 14 "Doing the Right Thing", p. 586–588 (predictive
  systems, accountability, explainability); ch. 2 "Describing Performance",
  p. 37–42 (load shedding, tail latency)

## Context

Users get a signal, a position size and risk numbers. M6 adds a plain-language
explanation: why the signal is what it is, what could go wrong, and what would
invalidate it. A language model writes fluent text, but it also writes fluent
numbers it never saw, and in a tool that sizes positions an invented VaR or
"price target" is worse than no explanation. Three constraints:

- **Free to run.** The project must cost nothing, so no paid LLM API.
- **Numbers are ours.** CLAUDE.md rule 9: the model never computes a number.
- **The only external call on a request path** (rule 4). It is slow (tens of
  seconds on a laptop) and the model can serve only a few requests at once.

## Decision

- **A local open model through Ollama** (`adapters/ollama.py`), default
  `qwen3:4b` (2.5 GB, fits a 16 GB laptop next to Postgres). It sits behind
  the provider-neutral `LLMProvider` port (`ports/llm.py`), so the model or
  provider is a config change. CI never calls a model: `adapters/fake_llm.py`.
- **Facts only through tools** (`services/analysis_tools.py`): `get_signal`,
  `get_risk`, `get_news`, `get_backtest`, read-only over our database, with
  closed input schemas. Aggregates are computed in the tool, floats rounded so
  they can be quoted exactly, and staleness is part of the output (a year-old
  signal says so).
- **The service gathers the facts, the model writes** (`services/explain.py`).
  All four tools are read before the first model turn and put in the prompt
  (`explain_prefetch_tools`). Tools left out of that list are offered to the
  model in turns capped at 256 tokens. This was a measured change, see
  Consequences.
- **Structured answer** (`services/explanation.py`): thesis, risks,
  invalidation, stance, sent as the output JSON Schema and validated; one
  repair attempt, then the request fails instead of showing invalid output.
- **Grounding check** (`domain/grounding.py`): every number and date in the
  answer must match a tool value (as written, rounded, as a percentage, or
  unsigned). Ungrounded numbers are listed in the response, not hidden.
- **Load shedding** (`infra/concurrency.py`): at most
  `explain_max_concurrency` (default 2) explanations at once; the rest get 503
  with `Retry-After` immediately instead of queueing behind the model.
- **Streamed over SSE** (`api/v1/explain.py`) with tool events first, so the
  user sees progress long before the answer.
- Every response carries "Educational and research use only. Not investment
  advice.", and the system prompt forbids buy/sell advice.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Paid frontier API (Claude, GPT) | Best quality, fast, strong tool use | Costs money per request; keys to manage | Violates the free-to-run constraint |
| Free cloud tiers (Gemini, Groq) | Better models than a 4B local one | Daily/minute caps, data may be used for training, an outage or quota ends the feature | Free today is not free tomorrow; a local model has no quota |
| Give the model raw data and let it compute | Fewer tools | Arithmetic and recall errors look exactly like facts | Violates rule 9; nothing to check against |
| Template text, no LLM | Deterministic, instant | No answer to a user's own question | Kept as the fallback idea if the model proves unreliable |
| Queue requests instead of shedding | No 503s | Every queued user waits for all earlier ones; clients retry on top | Retry-storm risk (ADR-005); a fast "busy" is better |

## Consequences

- No running cost and no data leaves the machine. In exchange, answers come
  from a small model, less articulate than a paid API.
- The grounding check proves a number was not invented, not that it is used
  in the right sentence. It can't catch "VaR is 3%" when 3% was the CVaR.
- **Letting the model choose its tools was too slow and added nothing.** The
  first version let the model call tools over several turns. Measured on an
  Apple Silicon laptop with `qwen3:4b`, time to first answer token was 178 s
  (p50): before each tool call the model wrote 700 to 2,048 tokens of preamble,
  and after the results a prose answer the service discarded. Prefetching
  `get_signal` and `get_risk` cut it to 16 s, but the model then asked for news
  in 0 of 12 cases, news questions included. Prefetching all four: **2.6 s p50,
  3.5 s p95**, and fully grounded answers rose from 9/12 to 11/12. The p95 is
  still above the 2 s target (`docs/nfr.md`). The trade: the model no longer
  picks its data, because a model this size picks badly. Tool calling stays in
  the code for a larger model.
- Ungrounded numbers seen so far are textbook constants the model brought
  from its training (RSI 30/70 "oversold/overbought" levels), which the check
  rightly flags: they are not in our data.

## Evidence

- `tests/unit/test_grounding.py`: quoted, rounded, percentage and unsigned
  forms pass; invented prices, returns and off-by-one digits are flagged;
  property test: any value quoted verbatim is grounded.
- `tests/integration/test_api_explain.py`: event order, prefetch, model-chosen
  tools when the prefetch is narrower, tool errors, repair then failure on
  malformed output, LLM timeout as a retryable error event, 503 + `Retry-After`
  over the cap.
- `scripts/eval_grounding.py` → [`docs/ml/grounding-eval.md`](../ml/grounding-eval.md),
  12 cases on real data with `qwen3:4b`: valid explanations 12/12 (no repair
  needed), fully grounded answers 11/12, numbers grounded 151/152 (99.3%),
  first token 2.6 s p50 / 3.5 s p95. The three runs behind the latency
  history above used the same script and cases. With the scripted model
  (`--llm fake`) the check caught 3/3 planted numbers with no false alarms.

## Revisit when

- The grounding rate measured by `scripts/eval_grounding.py` drops below 75%
  of answers, or valid output below 90%: try a larger local model or template
  fallback.
- A larger or hosted model is used: re-measure whether letting it choose
  tools (`explain_prefetch_tools`) improves answers enough to pay for the turn.
- A budget for a hosted model exists: swap the adapter, keep tools and checks.
- More than one API process serves `/explain`: move the concurrency cap to
  Redis.
