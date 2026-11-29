import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { BacktestDetail } from "../api/types";
import { day, num, pct } from "../lib/format";

type Metrics = Record<string, number | null | undefined>;

const ROWS: { key: string; label: string; format: (v: number | null | undefined) => string }[] = [
  { key: "cagr", label: "Annual return (CAGR)", format: (v) => pct(v) },
  { key: "total_return", label: "Total return", format: (v) => pct(v, 0) },
  { key: "volatility", label: "Volatility", format: (v) => pct(v) },
  { key: "sharpe", label: "Sharpe", format: (v) => num(v) },
  { key: "max_drawdown", label: "Worst drawdown", format: (v) => pct(v) },
  { key: "avg_turnover", label: "Daily turnover", format: (v) => pct(v) },
];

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
    metric: key === "cagr" ? "Annual return" : "Worst drawdown",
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
      </p>
      <p className="muted">
        Out of sample {day(String(m.oos_start ?? ""))} to {day(String(m.oos_end ?? ""))}, {result.config.strategy as string},
        top {String(result.config.top_n)}, code {result.code_version}.
      </p>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Metric</th>
              <th scope="col" className="num">
                Strategy, after costs
              </th>
              <th scope="col" className="num">
                {symbol}, buy and hold
              </th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row) => (
              <tr key={row.key}>
                <th scope="row">{row.label}</th>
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
