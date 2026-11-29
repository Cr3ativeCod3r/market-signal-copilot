import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { newIdempotencyKey, useBacktest, useComparison, useCreateBacktest } from "../api/backtests";
import type { BacktestCreate, BacktestDetail } from "../api/types";
import { BacktestResult } from "../components/BacktestResult";
import { Loading, ProblemNotice } from "../components/States";
import { pct } from "../lib/format";
import { useSingleFlight } from "../lib/useSingleFlight";

const STATUS: Record<string, string> = {
  queued: "Queued: the worker picks it up within a minute.",
  running: "Running: a full walk-forward run takes a few minutes.",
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
        Run a backtest
      </h2>
      <p className="muted">
        A walk-forward test on a stored feature snapshot, after transaction costs, next to buy-and-hold SPY.
        The same inputs return the stored result instead of running again.
      </p>
      <label className="field">
        Snapshot id
        <input
          required
          pattern="[0-9a-f]{16}"
          placeholder="eaf9b5dcd62528a3"
          value={form.snapshot_id}
          onChange={(e) => setForm({ ...form, snapshot_id: e.target.value.trim() })}
        />
      </label>
      <label className="field">
        Strategy
        <select value={form.strategy} onChange={(e) => setForm({ ...form, strategy: e.target.value as BacktestCreate["strategy"] })}>
          <option value="lgbm">LightGBM probability</option>
          <option value="baseline">Momentum and sentiment rule</option>
        </select>
      </label>
      <label className="field">
        Stocks held
        <input
          type="number"
          min={1}
          max={50}
          value={form.top_n}
          onChange={(e) => setForm({ ...form, top_n: Number(e.target.value) })}
        />
      </label>
      <button type="submit" className="button" disabled={create.isPending}>
        {create.isPending ? "Submitting…" : "Run backtest"}
      </button>
      {create.isError && <ProblemNotice error={create.error} />}
    </form>
  );
}

function Status({ backtest }: { backtest: BacktestDetail }) {
  return (
    <p className={`run-status run-status-${backtest.status}`} role="status">
      Backtest #{backtest.id}: {STATUS[backtest.status] ?? backtest.status}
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
          <strong>Different snapshots.</strong> These runs cover different stocks or periods; the difference is
          not like for like.
        </p>
      )}
      <dl className="ledger">
        {Object.entries(difference).map(([metric, value]) => (
          <div key={metric} className="ledger-row">
            <dt>{metric.replace(/_/g, " ")}, #{b} minus #{a}</dt>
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
      <h1 className="page-title">Backtests</h1>
      <p className="page-lede">
        Every result is after costs and next to buy-and-hold. A strategy that trails the benchmark is reported as
        trailing.
      </p>
      <div className="backtests">
        <NewBacktest key={id ?? "new"} onCreated={show} />
        <div className="backtest-view">
          {id === null ? (
            <p className="muted">Run a backtest, or open one by id: /backtests?id=1.</p>
          ) : backtest.isPending ? (
            <Loading what={`backtest #${id}`} />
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
                  <label className="field">
                    Compare with backtest #
                    <input inputMode="numeric" value={compareWith} onChange={(e) => setCompareWith(e.target.value)} />
                  </label>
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
