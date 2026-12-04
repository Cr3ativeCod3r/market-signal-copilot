import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { BacktestDetail } from "../api/types";
import { day, num, pct } from "../lib/format";
import type { GlossaryKey } from "../lib/glossary";
import { InfoTip } from "./InfoTip";

type Metrics = Record<string, number | null | undefined>;

const ROWS: {
  key: string;
  label: string;
  topic: GlossaryKey;
  format: (v: number | null | undefined) => string;
}[] = [
  { key: "cagr", label: "Yearly return", topic: "cagr", format: (v) => pct(v) },
  { key: "total_return", label: "Total return", topic: "totalReturn", format: (v) => pct(v, 0) },
  { key: "volatility", label: "Swings", topic: "volatility", format: (v) => pct(v) },
  { key: "sharpe", label: "Return per unit of risk", topic: "sharpe", format: (v) => num(v) },
  { key: "max_drawdown", label: "Worst fall", topic: "drawdown", format: (v) => pct(v) },
  { key: "avg_turnover", label: "Daily trading", topic: "turnover", format: (v) => pct(v) },
];

const STRATEGY: Record<string, string> = { lgbm: "machine learning", baseline: "simple rule" };

function metrics(raw: unknown): Metrics {
  return raw && typeof raw === "object" ? (raw as Metrics) : {};
}

/** Strategy after costs next to buy-and-hold of the benchmark, never alone. */
export function BacktestResult({ backtest }: { backtest: BacktestDetail }) {
  const result = backtest.result;
  if (!result) return null;
  const m = result.metrics as Record<string, unknown>;
  const strategy = metrics(m.strategy);
  const benchmark = metrics(m.benchmark);
  const symbol = typeof m.benchmark_symbol === "string" ? m.benchmark_symbol : "benchmark";
  const excess = typeof m.excess_cagr === "number" ? m.excess_cagr : null;
  const chart = ["cagr", "max_drawdown"].map((key) => ({
    metric: key === "cagr" ? "Yearly return" : "Worst fall",
    Strategy: (strategy[key] ?? 0) * 100,
    [symbol]: (benchmark[key] ?? 0) * 100,
  }));

  return (
    <div className="backtest-result">
      <p className={`verdict ${excess !== null && excess < 0 ? "verdict-behind" : ""}`}>
        {excess === null
          ? "No benchmark comparison stored."
          : excess < 0
            ? `After costs the strategy trailed ${symbol} by ${pct(-excess)} a year.`
            : `After costs the strategy beat ${symbol} by ${pct(excess)} a year.`}
        <span className="verdict-plain">
          {excess === null
            ? ""
            : excess < 0
              ? " In short: simply holding the whole market would have done better."
              : " In short: it did better than simply holding the whole market, in this period."}
        </span>
      </p>
      <p className="muted">
        Tested on {day(String(m.oos_start ?? ""))} to {day(String(m.oos_end ?? ""))}, a period the method never saw
        while learning. Method: {STRATEGY[String(result.config.strategy)] ?? String(result.config.strategy)}, holding the
        top {String(result.config.top_n)} stocks. Code version {result.code_version}.
      </p>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Metric</th>
              <th scope="col" className="num">
                This strategy, after costs
              </th>
              <th scope="col" className="num">
                Whole market ({symbol}), just held
              </th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row) => (
              <tr key={row.key}>
                <th scope="row">
                  <span className="th-inner">
                    {row.label}
                    <InfoTip topic={row.topic} />
                  </span>
                </th>
                <td className="num">{row.format(strategy[row.key])}</td>
                <td className="num">{row.format(benchmark[row.key])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="bar-chart" aria-hidden="true">
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={chart} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="2 4" stroke="var(--rule)" vertical={false} />
            <XAxis dataKey="metric" tickLine={false} />
            <YAxis unit="%" tickLine={false} axisLine={false} />
            <Tooltip formatter={(v: number) => `${v.toFixed(1)}%`} />
            <Legend />
            <Bar dataKey="Strategy" fill="var(--source)" />
            <Bar dataKey={symbol} fill="var(--ink-muted)" />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
