import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { newIdempotencyKey, useBacktest, useComparison, useCreateBacktest } from "../api/backtests";
import type { BacktestCreate, BacktestDetail } from "../api/types";
import { BacktestResult } from "../components/BacktestResult";
import { Field, TitleWithInfo } from "../components/InfoTip";
import { Loading, ProblemNotice } from "../components/States";
import { pct } from "../lib/format";
import { useSingleFlight } from "../lib/useSingleFlight";

const STATUS: Record<string, string> = {
  queued: "Queued. It starts within a minute; this page updates by itself.",
  running: "Running. A full test takes a few minutes; this page updates by itself.",
  succeeded: "Finished.",
  failed: "Failed.",
};

function NewBacktest({ onCreated }: { onCreated: (id: number) => void }) {
  // Created once when the form opens: every submit of this form is the same request.
  const [key] = useState(newIdempotencyKey);
  const create = useCreateBacktest(key);
  const [form, setForm] = useState<BacktestCreate>({ snapshot_id: "", strategy: "lgbm", top_n: 10, seed: 0 });

  const once = useSingleFlight();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    once((done) =>
      create.mutate(form, { onSuccess: (created) => onCreated(created.id), onSettled: done }),
    );
  };

  return (
    <form className="form" onSubmit={submit} aria-labelledby="new-title">
      <h2 id="new-title" className="section-title">
        Run a new test
      </h2>
      <p className="muted">
        Pick the data and the method, and the system replays it over past years, after trading costs, next to simply
        holding the whole market. Running the same test twice returns the stored result.
      </p>
      <Field label="Data snapshot code" topic="snapshot">
        {(id) => (
          <input
            id={id}
            required
            pattern="[0-9a-f]{16}"
            title="16 characters: digits and the letters a to f"
            placeholder="eaf9b5dcd62528a3"
            value={form.snapshot_id}
            onChange={(e) => setForm({ ...form, snapshot_id: e.target.value.trim() })}
          />
        )}
      </Field>
      <Field label="Strategy" topic="strategy">
        {(id) => (
          <select
            id={id}
            value={form.strategy}
            onChange={(e) => setForm({ ...form, strategy: e.target.value as BacktestCreate["strategy"] })}
          >
            <option value="lgbm">Machine learning</option>
            <option value="baseline">Simple rule (past gains + news)</option>
          </select>
        )}
      </Field>
      <Field label="Stocks held" topic="topN">
        {(id) => (
          <input
            id={id}
            type="number"
            min={1}
            max={50}
            value={form.top_n}
            onChange={(e) => setForm({ ...form, top_n: Number(e.target.value) })}
          />
        )}
      </Field>
      <button type="submit" className="button" disabled={create.isPending}>
        {create.isPending ? "Starting…" : "Run test"}
      </button>
      {create.isError && <ProblemNotice error={create.error} />}
    </form>
  );
}

function Status({ backtest }: { backtest: BacktestDetail }) {
  return (
    <p className={`run-status run-status-${backtest.status}`} role="status">
      Test #{backtest.id}: {STATUS[backtest.status] ?? backtest.status}
      {backtest.error ? ` ${backtest.error}` : ""}
    </p>
  );
}

function Comparison({ a, b }: { a: number; b: number }) {
  const query = useComparison(a, b);
  if (query.isPending) return <Loading what="the comparison" />;
  if (query.isError) return <ProblemNotice error={query.error} />;
  const { difference, same_snapshot } = query.data;
  return (
    <div>
      {!same_snapshot && (
        <p className="staleness staleness-stale" role="status">
          <strong>Different data.</strong> These tests cover different stocks or years, so the difference is not a
          fair comparison.
        </p>
      )}
      <dl className="ledger">
        {Object.entries(difference).map(([metric, value]) => (
          <div key={metric} className="ledger-row">
            <dt>
              {metric.replace(/_/g, " ")}, test #{b} minus test #{a}
            </dt>
            <dd className="ledger-value">{metric.includes("sharpe") ? value.toFixed(2) : pct(value)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function BacktestsPage() {
  const [params, setParams] = useSearchParams();
  const idParam = params.get("id");
  const id = idParam && /^\d+$/.test(idParam) ? Number(idParam) : null;
  const [compareWith, setCompareWith] = useState("");
  const compare = params.get("compare");
  const backtest = useBacktest(id);

  const show = (next: number) => setParams({ id: String(next) });

  return (
    <section>
      <TitleWithInfo as="h1" className="page-title" topic="backtestsPage">
        Strategy tests
      </TitleWithInfo>
      <p className="page-lede">
        Would a method have made money in the past? Each test replays it over earlier years, after trading costs, and
        sets it next to simply buying the whole market and holding. If it did worse, the page says so.
      </p>
      <div className="backtests">
        <NewBacktest key={id ?? "new"} onCreated={show} />
        <div className="backtest-view">
          {id === null ? (
            <p className="muted">
              Results appear here. Run a test with the form, or open an earlier one by its number in the address, for
              example /backtests?id=1.
            </p>
          ) : backtest.isPending ? (
            <Loading what={`test #${id}`} />
          ) : backtest.isError ? (
            <ProblemNotice error={backtest.error} />
          ) : (
            <>
              <Status backtest={backtest.data} />
              <BacktestResult backtest={backtest.data} />
              {backtest.data.status === "succeeded" && (
                <form
                  className="inline-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (/^\d+$/.test(compareWith)) setParams({ id: String(id), compare: compareWith });
                  }}
                >
                  <Field label="Compare with test number" topic="compare">
                    {(fieldId) => (
                      <input
                        id={fieldId}
                        inputMode="numeric"
                        value={compareWith}
                        onChange={(e) => setCompareWith(e.target.value)}
                      />
                    )}
                  </Field>
                  <button type="submit" className="button button-quiet">
                    Compare
                  </button>
                </form>
              )}
              {compare && /^\d+$/.test(compare) && <Comparison a={id} b={Number(compare)} />}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
