import { useEffect, useMemo, useReducer, useRef, useState, type FormEvent } from "react";
import { streamExplanation, type ExplainEvent, type Explanation, type Grounding } from "../api/explain";
import { facts as flatten } from "../lib/provenance";
import { Field } from "./InfoTip";
import { ProblemNotice } from "./States";
import { SourcedText } from "./SourcedText";

const TOOL_LABELS: Record<string, string> = {
  get_signal: "Read the signal",
  get_risk: "Read risk and size",
  get_news: "Read recent news",
  get_backtest: "Read the latest backtest",
};

const STANCE: Record<Explanation["stance"], string> = {
  supports: "Overall: the news and past tests back this signal up",
  mixed: "Overall: the evidence points both ways",
  contradicts: "Overall: the news and past tests argue against this signal",
};

interface Step {
  name: string;
  ok: boolean;
  error: string | null;
}

// Stream progress is UI state for one request, not server state, so it lives
// here rather than in the query cache.
interface State {
  phase: "idle" | "streaming" | "done" | "failed";
  steps: Step[];
  characters: number;
  retried: boolean;
  result: { explanation: Explanation; grounding: Grounding } | null;
  failure: { detail: string; retryable: boolean } | null;
  refused: unknown;
  model: string | null;
}

const INITIAL: State = {
  phase: "idle",
  steps: [],
  characters: 0,
  retried: false,
  result: null,
  failure: null,
  refused: null,
  model: null,
};

type Action = { type: "start" } | { type: "event"; event: ExplainEvent } | { type: "refused"; error: unknown };

function reducer(state: State, action: Action): State {
  if (action.type === "start") return { ...INITIAL, phase: "streaming" };
  if (action.type === "refused") return { ...state, phase: "failed", refused: action.error };
  const { event } = action;
  switch (event.event) {
    case "started":
      return { ...state, model: event.data.model };
    case "tool":
      return { ...state, steps: [...state.steps, { name: event.data.name, ok: event.data.ok, error: event.data.error }] };
    case "token":
      return { ...state, characters: state.characters + event.data.text.length };
    case "retry":
      return { ...state, characters: 0, retried: true };
    case "explanation":
      return { ...state, phase: "done", result: event.data };
    case "error":
      return { ...state, phase: "failed", failure: event.data };
  }
}

export function ExplainPanel({ symbol, sources }: { symbol: string; sources: Record<string, unknown> }) {
  const [state, dispatch] = useReducer(reducer, INITIAL);
  const [question, setQuestion] = useState("");
  const abort = useRef<AbortController | null>(null);
  const known = useMemo(() => flatten(sources), [sources]);

  useEffect(() => () => abort.current?.abort(), []);

  const run = (e: FormEvent) => {
    e.preventDefault();
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    dispatch({ type: "start" });
    streamExplanation(symbol, question.trim() || null, (event) => dispatch({ type: "event", event }), controller.signal).catch(
      (error: unknown) => {
        if (!controller.signal.aborted) dispatch({ type: "refused", error });
      },
    );
  };

  const ungrounded = new Set(state.result?.grounding.ungrounded ?? []);
  const busy = state.phase === "streaming";

  return (
    <div className="explain">
      <form className="explain-ask" onSubmit={run}>
        <Field label={`Your question about ${symbol} (optional)`} topic="question">
          {(id) => (
            <input
              id={id}
              value={question}
              maxLength={500}
              placeholder="Why is the signal what it is, and what are the risks?"
              onChange={(e) => setQuestion(e.target.value)}
            />
          )}
        </Field>
        <button type="submit" className="button" disabled={busy}>
          {busy ? "Explaining…" : "Explain this signal"}
        </button>
      </form>

      {state.steps.length > 0 && (
        <ol className="steps" aria-label="What the explanation read">
          {state.steps.map((step, i) => (
            <li key={`${step.name}-${i}`} className={step.ok ? undefined : "step-failed"}>
              {TOOL_LABELS[step.name] ?? step.name}
              {step.ok ? "" : `: ${step.error}`}
            </li>
          ))}
        </ol>
      )}

      {busy && (
        <p className="state-loading" role="status">
          {state.retried ? "The first draft was malformed; rewriting. " : ""}
          {state.characters > 0
            ? `Writing the note (${state.characters} characters so far)…`
            : "Reading our data… this usually takes a few seconds."}
        </p>
      )}

      {state.phase === "failed" &&
        (state.refused ? (
          <ProblemNotice error={state.refused} />
        ) : state.failure ? (
          <div className="state state-error" role="alert">
            <p className="state-title">The explanation failed</p>
            <p>{state.failure.detail}</p>
            {state.failure.retryable && <p>This can work on a second try.</p>}
          </div>
        ) : null)}

      {state.result && (
        <article className="note" aria-label={`Explanation of ${symbol}`}>
          <p className="note-stance">{STANCE[state.result.explanation.stance]}</p>
          <p className="note-thesis">
            <SourcedText text={state.result.explanation.thesis} known={known} ungrounded={ungrounded} />
          </p>
          <h3>What could go wrong</h3>
          <ul>
            {state.result.explanation.risks.map((r) => (
              <li key={r}>
                <SourcedText text={r} known={known} ungrounded={ungrounded} />
              </li>
            ))}
          </ul>
          <h3>What would make it wrong</h3>
          <ul>
            {state.result.explanation.invalidation.map((r) => (
              <li key={r}>
                <SourcedText text={r} known={known} ungrounded={ungrounded} />
              </li>
            ))}
          </ul>
          <p className={`grounding ${state.result.grounding.grounded ? "" : "grounding-warn"}`}>
            {state.result.grounding.checked === 0
              ? "The note quotes no numbers."
              : state.result.grounding.grounded
                ? `All ${state.result.grounding.checked} numbers come from our data. Hover a blue number to see where it comes from.`
                : `${state.result.grounding.ungrounded.length} of ${state.result.grounding.checked} numbers are not in our data (marked in red). The model brought them; treat them as unverified.`}
          </p>
          <p className="note-foot">
            Written by {state.model ?? "a local model"} from our data only. Educational and research use only. Not
            investment advice.
          </p>
        </article>
      )}
    </div>
  );
}
