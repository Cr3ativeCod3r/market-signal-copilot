import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { MODELS, useSignals, type Direction } from "../api/signals";
import type { Signal } from "../api/types";
import { StalenessBadge } from "../components/StalenessBadge";
import { Empty, Loading, ProblemNotice } from "../components/States";
import { day, num, pct, price } from "../lib/format";

type SortKey = "score" | "symbol" | "weight" | "vol" | "var";

const SORTS: Record<SortKey, (s: Signal) => number | string> = {
  score: (s) => s.score,
  symbol: (s) => s.symbol,
  weight: (s) => s.risk.weight ?? -1,
  vol: (s) => s.risk.vol_forecast ?? -1,
  var: (s) => s.risk.var ?? -1,
};

const DIRECTIONS: { value: Direction | null; label: string }[] = [
  { value: null, label: "All" },
  { value: "long", label: "Long" },
  { value: "neutral", label: "Neutral" },
  { value: "avoid", label: "Avoid" },
];

function SortHeader({
  label,
  sortKey,
  sort,
  onSort,
  numeric = true,
}: {
  label: string;
  sortKey: SortKey;
  sort: { key: SortKey; desc: boolean };
  onSort: (key: SortKey) => void;
  numeric?: boolean;
}) {
  const active = sort.key === sortKey;
  return (
    <th
      scope="col"
      className={numeric ? "num" : undefined}
      aria-sort={active ? (sort.desc ? "descending" : "ascending") : "none"}
    >
      <button type="button" className="sort" onClick={() => onSort(sortKey)}>
        {label}
        <span aria-hidden="true">{active ? (sort.desc ? " ▾" : " ▴") : ""}</span>
      </button>
    </th>
  );
}

export function SignalsPage() {
  const [params, setParams] = useSearchParams();
  const model = params.get("model") ?? MODELS[0].id;
  const direction = (params.get("direction") as Direction | null) ?? null;
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "score", desc: true });
  const query = useSignals(model, direction);

  const rows = useMemo(() => {
    const all = query.data?.pages.flatMap((p) => p.items) ?? [];
    const key = SORTS[sort.key];
    return [...all].sort((a, b) => {
      const [x, y] = [key(a), key(b)];
      const order = x < y ? -1 : x > y ? 1 : 0;
      return sort.desc ? -order : order;
    });
  }, [query.data, sort]);

  const first = query.data?.pages[0];
  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };
  const onSort = (key: SortKey) =>
    setSort((s) => ({ key, desc: s.key === key ? !s.desc : key !== "symbol" }));

  return (
    <section>
      <h1 className="page-title">Signals</h1>
      <p className="page-lede">
        One row per S&amp;P 500 member for the latest session: the signal, the suggested share of capital
        after risk limits, and what a bad day could cost.
      </p>

      <div className="toolbar">
        <label className="field">
          Model
          <select value={model} onChange={(e) => setParam("model", e.target.value)}>
            {MODELS.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <div className="segmented" role="group" aria-label="Direction">
          {DIRECTIONS.map((d) => (
            <button
              key={d.label}
              type="button"
              aria-pressed={direction === d.value}
              onClick={() => setParam("direction", d.value)}
            >
              {d.label}
            </button>
          ))}
        </div>
      </div>

      {first && <StalenessBadge staleness={first.staleness} dataAsOf={first.data_as_of} />}

      {query.isPending ? (
        <Loading what="signals" />
      ) : query.isError ? (
        <ProblemNotice error={query.error} onRetry={() => void query.refetch()} />
      ) : rows.length === 0 ? (
        <Empty>
          <p>No {direction ?? ""} signals for this session.</p>
          <p>The worker writes signals after each NYSE close; run it, or pick another direction.</p>
        </Empty>
      ) : (
        <>
          <div className="table-wrap">
            <table className="table">
              <caption className="visually-hidden">
                Signals for {day(first?.as_of_date)}, model {model}
              </caption>
              <thead>
                <tr>
                  <SortHeader label="Stock" sortKey="symbol" sort={sort} onSort={onSort} numeric={false} />
                  <th scope="col">Sector</th>
                  <th scope="col">Signal</th>
                  <SortHeader label="Score" sortKey="score" sort={sort} onSort={onSort} />
                  <th scope="col" className="num">
                    Probability
                  </th>
                  <SortHeader label="Weight" sortKey="weight" sort={sort} onSort={onSort} />
                  <SortHeader label="Volatility" sortKey="vol" sort={sort} onSort={onSort} />
                  <SortHeader label="1-day VaR" sortKey="var" sort={sort} onSort={onSort} />
                  <th scope="col" className="num">
                    Last close
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.symbol}>
                    <th scope="row">
                      <Link to={`/tickers/${s.symbol}`} className="symbol">
                        {s.symbol}
                      </Link>
                      <span className="name">{s.name}</span>
                    </th>
                    <td>{s.sector ?? "n/a"}</td>
                    <td>
                      <span className={`direction direction-${s.direction}`}>{s.direction}</span>
                      {s.incomplete && (
                        <span className="flag" title="Some inputs (prices, news or macro) were missing">
                          partial inputs
                        </span>
                      )}
                    </td>
                    <td className="num">{num(s.score)}</td>
                    <td className="num">{pct(s.prob)}</td>
                    <td className="num">{pct(s.risk.weight)}</td>
                    <td className="num">{pct(s.risk.vol_forecast, 0)}</td>
                    <td className="num">{pct(s.risk.var)}</td>
                    <td className="num">{price(s.last_close)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="table-foot">
            {rows.length} signals shown. Weight is the suggested share of capital after volatility targeting
            and position, sector and total caps.
            {query.hasNextPage && (
              <button
                type="button"
                className="button button-quiet"
                disabled={query.isFetchingNextPage}
                onClick={() => void query.fetchNextPage()}
              >
                {query.isFetchingNextPage ? "Loading…" : "Load more"}
              </button>
            )}
          </p>
        </>
      )}
    </section>
  );
}
