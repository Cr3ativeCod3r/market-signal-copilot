import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { MODELS, useSignals, type Direction } from "../api/signals";
import type { Signal } from "../api/types";
import { Guide } from "../components/Guide";
import { Field, InfoTip, TitleWithInfo } from "../components/InfoTip";
import { Outlook } from "../components/Outlook";
import { StalenessBadge } from "../components/StalenessBadge";
import { Empty, Loading, ProblemNotice } from "../components/States";
import { day, num, pct, price } from "../lib/format";
import { OUTLOOK, outlookLabel, type GlossaryKey } from "../lib/glossary";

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
  { value: "long", label: outlookLabel("long") },
  { value: "neutral", label: outlookLabel("neutral") },
  { value: "avoid", label: outlookLabel("avoid") },
];

function SortHeader({
  label,
  sortKey,
  sort,
  onSort,
  topic,
  numeric = true,
}: {
  label: string;
  sortKey: SortKey;
  sort: { key: SortKey; desc: boolean };
  onSort: (key: SortKey) => void;
  topic?: GlossaryKey;
  numeric?: boolean;
}) {
  const active = sort.key === sortKey;
  return (
    <th
      scope="col"
      className={numeric ? "num" : undefined}
      aria-sort={active ? (sort.desc ? "descending" : "ascending") : "none"}
    >
      <span className="th-inner">
        <button type="button" className="sort" onClick={() => onSort(sortKey)}>
          {label}
          <span aria-hidden="true">{active ? (sort.desc ? " ▾" : " ▴") : ""}</span>
        </button>
        {topic && <InfoTip topic={topic} />}
      </span>
    </th>
  );
}

function Header({ label, topic, numeric = false }: { label: string; topic: GlossaryKey; numeric?: boolean }) {
  return (
    <th scope="col" className={numeric ? "num" : undefined}>
      <span className="th-inner">
        {label}
        <InfoTip topic={topic} />
      </span>
    </th>
  );
}

function HowToRead() {
  return (
    <Guide id="signals" title="New here? How to read this page">
      <ol>
        <li>
          Each row is one large US company. The <strong>Outlook</strong> column says how the system rates it against the
          rest of the market:{" "}
          {Object.entries(OUTLOOK).map(([key, o], i) => (
            <span key={key}>
              {i > 0 && ", "}
              <span className={`direction direction-${key}`}>
                {o.mark} {o.label}
              </span>
            </span>
          ))}
          .
        </li>
        <li>
          <strong>Suggested size</strong> is how much of your money the system would put in, at most.{" "}
          <strong>Bad-day loss</strong> is how much the stock could drop on a bad day.
        </li>
        <li>
          Click a stock's symbol to see its price chart, news, and a short explanation written in plain words.
        </li>
        <li>
          Not sure what a column means? Click the <span className="info info-inline">i</span> next to it.
        </li>
      </ol>
      <p className="guide-note">
        These are statistical estimates from free data, for learning and research. They are often wrong and are not
        advice to buy or sell.
      </p>
    </Guide>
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
      <TitleWithInfo as="h1" className="page-title" topic="signalsPage">
        Today's signals
      </TitleWithInfo>
      <p className="page-lede">
        How the system rates each of the 500 largest US companies after the last market close, how much it would
        invest, and what a bad day could cost.
      </p>

      <HowToRead />

      <div className="toolbar">
        <Field label="Method" topic="model">
          {(id) => (
            <select id={id} value={model} onChange={(e) => setParam("model", e.target.value)}>
              {MODELS.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <div className="field">
          <span className="field-label">
            <span id="direction-label">Show</span>
            <InfoTip topic="directionFilter" />
          </span>
          <div className="segmented" role="group" aria-labelledby="direction-label">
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
      </div>

      {first && <StalenessBadge staleness={first.staleness} dataAsOf={first.data_as_of} />}

      {query.isPending ? (
        <Loading what="signals" />
      ) : query.isError ? (
        <ProblemNotice error={query.error} onRetry={() => void query.refetch()} />
      ) : rows.length === 0 ? (
        <Empty>
          <p>No {direction ? `"${outlookLabel(direction)}" ` : ""}stocks for the latest trading day.</p>
          <p>Try another filter. If the list stays empty, the nightly update hasn't produced signals yet.</p>
        </Empty>
      ) : (
        <>
          <div className="table-wrap">
            <table className="table">
              <caption className="visually-hidden">
                Signals for {day(first?.as_of_date)}, method {model}
              </caption>
              <thead>
                <tr>
                  <SortHeader label="Stock" sortKey="symbol" sort={sort} onSort={onSort} numeric={false} />
                  <Header label="Industry" topic="industry" />
                  <Header label="Outlook" topic="outlook" />
                  <SortHeader label="Strength" sortKey="score" sort={sort} onSort={onSort} topic="strength" />
                  <Header label="Chance to beat market" topic="chance" numeric />
                  <SortHeader label="Suggested size" sortKey="weight" sort={sort} onSort={onSort} topic="size" />
                  <SortHeader label="Expected swings" sortKey="vol" sort={sort} onSort={onSort} topic="swings" />
                  <SortHeader label="Bad-day loss" sortKey="var" sort={sort} onSort={onSort} topic="badDay" />
                  <Header label="Last price" topic="lastPrice" numeric />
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
                      <Outlook direction={s.direction} />
                      {s.incomplete && (
                        <span className="flag">
                          partial data
                          <InfoTip topic="partialInputs" />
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
            {rows.length} stocks shown. Click a column name to sort, or a symbol for details.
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
