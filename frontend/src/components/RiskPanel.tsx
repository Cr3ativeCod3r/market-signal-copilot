import type { TickerSignal } from "../api/types";
import { day, num, pct, price } from "../lib/format";

interface Row {
  label: string;
  value: string;
  note: string;
}

/**
 * The signal's risk ledger: each figure with one plain sentence on what it
 * means. These are the same values the explanation model reads.
 */
export function RiskPanel({ facts }: { facts: TickerSignal }) {
  const { signal: s, risk: r } = facts;
  const confidence = pct(r.var_confidence, 0);
  const rows: Row[] = [
    {
      label: "Suggested weight",
      value: pct(r.weight),
      note:
        s.direction === "long"
          ? "Share of capital after volatility targeting and position, sector and total caps."
          : "Zero: only long signals get a position.",
    },
    {
      label: "Volatility forecast",
      value: pct(r.vol_forecast, 1),
      note: `Annualized, next 21 sessions, from the ${r.vol_source === "ewma" ? "EWMA fallback" : "volatility model"}.`,
    },
    {
      label: `1-day VaR, ${confidence}`,
      value: pct(r.var_1d),
      note: `On ${confidence} of days the position should lose less than this.`,
    },
    {
      label: "1-day CVaR",
      value: pct(r.cvar_1d),
      note: "The average loss on the days that are worse than VaR.",
    },
    {
      label: "ATR stop",
      value: price(r.stop_price),
      note: `${pct(r.stop_distance)} below the close the signal was computed on.`,
    },
    {
      label: "Loss at the stop",
      value: pct(r.drawdown_at_stop, 2),
      note: "Share of the whole portfolio lost if stopped out. Gaps can make it worse.",
    },
  ];

  return (
    <div className="risk">
      <p className="risk-signal">
        <span className={`direction direction-${s.direction}`}>{s.direction}</span> signal, score{" "}
        {num(s.score)}
        {s.prob !== null && s.prob !== undefined ? `, probability ${pct(s.prob)}` : ""}
      </p>
      <p className="muted">
        {s.model_version}, computed for {day(s.as_of_date)}.
        {s.incomplete ? " Some inputs were missing." : ""}
      </p>
      {s.signal_status === "stale" && (
        <p className="staleness staleness-stale" role="status">
          <strong>Old signal.</strong> {s.signal_sessions_behind} sessions have closed since. The risk
          figures describe that day, not today.
        </p>
      )}
      <dl className="ledger">
        {rows.map((row) => (
          <div key={row.label} className="ledger-row">
            <dt>{row.label}</dt>
            <dd className="ledger-value">{row.value}</dd>
            <dd className="ledger-note">{row.note}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
