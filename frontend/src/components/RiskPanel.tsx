import { MODELS } from "../api/signals";
import type { TickerSignal } from "../api/types";
import { day, num, pct, price } from "../lib/format";
import type { GlossaryKey } from "../lib/glossary";
import { InfoTip } from "./InfoTip";
import { Outlook } from "./Outlook";

interface Row {
  label: string;
  topic: GlossaryKey;
  value: string;
  note: string;
}

export function methodName(modelVersion: string): string {
  return MODELS.find((m) => m.id === modelVersion)?.label ?? modelVersion;
}

/**
 * The signal's risk ledger: each figure with one plain sentence on what it
 * means and an "i" with more. These are the same values the explanation
 * model reads.
 */
export function RiskPanel({ facts }: { facts: TickerSignal }) {
  const { signal: s, risk: r } = facts;
  const confidence = pct(r.var_confidence, 0);
  const rows: Row[] = [
    {
      label: "Suggested size",
      topic: "size",
      value: pct(r.weight),
      note:
        s.direction === "long"
          ? "The most of your money the system would put in. Jumpy stocks get less, and there are limits per stock and industry."
          : "Zero: the system only invests in stocks that look strong.",
    },
    {
      label: "Expected swings",
      topic: "swings",
      value: pct(r.vol_forecast, 1),
      note: `How much the price may move up and down over a year${r.vol_source === "ewma" ? " (simple estimate from recent moves)" : ""}.`,
    },
    {
      label: "Bad-day loss",
      topic: "badDay",
      value: pct(r.var_1d),
      note: `On ${confidence} of days the stock should drop less than this.`,
    },
    {
      label: "Worst-day loss",
      topic: "worstDays",
      value: pct(r.cvar_1d),
      note: "The average drop on the rare days that are worse than that.",
    },
    {
      label: "Safety exit price",
      topic: "stop",
      value: price(r.stop_price),
      note: `${pct(r.stop_distance)} below the price the signal used. Selling there limits the loss.`,
    },
    {
      label: "Loss if the exit is hit",
      topic: "lossAtStop",
      value: pct(r.drawdown_at_stop, 2),
      note: "Share of your whole portfolio lost if sold at the exit price. Overnight jumps can make it worse.",
    },
  ];

  return (
    <div className="risk">
      <p className="risk-signal">
        <Outlook direction={s.direction} />
        <span className="risk-score">
          strength {num(s.score)}
          {s.prob !== null && s.prob !== undefined ? `, ${pct(s.prob)} chance to beat the market` : ""}
        </span>
      </p>
      <p className="muted">
        Method: {methodName(s.model_version)}. Worked out for {day(s.as_of_date)}.
        {s.incomplete ? " Some inputs were missing." : ""}
      </p>
      {s.signal_status === "stale" && (
        <p className="staleness staleness-stale" role="status">
          <strong>Old signal.</strong> {s.signal_sessions_behind} trading days have passed since. The figures below
          describe that day, not today.
        </p>
      )}
      <dl className="ledger">
        {rows.map((row) => (
          <div key={row.label} className="ledger-row">
            <dt>
              <span className="th-inner">
                <span>{row.label}</span>
                <InfoTip topic={row.topic} />
              </span>
            </dt>
            <dd className="ledger-value">{row.value}</dd>
            <dd className="ledger-note">{row.note}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
