import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ProblemError, get } from "../api/client";
import type { DataQualityIssue, DataQualityReport } from "../api/types";
import { TitleWithInfo } from "../components/InfoTip";
import { Empty, Loading, ProblemNotice } from "../components/States";
import { day, pct } from "../lib/format";

const CHECKS: { check: DataQualityIssue["check"]; title: string; meaning: string }[] = [
  {
    check: "missing_session",
    title: "Missing sessions",
    meaning: "The stock market was open but we have no price for that day. Usually a download that failed or hasn't run yet.",
  },
  {
    check: "price_jump",
    title: "Suspicious jumps",
    meaning:
      "The price moved more than 40% in one day. Real moves that big are rare; often the data provider missed a stock split.",
  },
  {
    check: "source_divergence",
    title: "Sources disagree",
    meaning: "Two data providers report closing prices more than 0.5% apart for the same day, so one of them is wrong.",
  },
];

function detail(issue: DataQualityIssue): string {
  const d = issue.detail as Record<string, unknown>;
  if (issue.check === "price_jump" && typeof d.move === "number") return `moved ${pct(d.move)}`;
  if (issue.check === "source_divergence") {
    const sources = Object.entries(d).filter(([k, v]) => k !== "gap" && typeof v === "number");
    const gap = typeof d.gap === "number" ? `, ${pct(d.gap, 2)} apart` : "";
    return `${sources.map(([k, v]) => `${k} ${String(v)}`).join(" vs ")}${gap}`;
  }
  return "";
}

export function DataQualityPage() {
  const query = useQuery({
    queryKey: ["data-quality"],
    queryFn: ({ signal }) => get<DataQualityReport>("/v1/admin/data-quality", undefined, signal),
  });

  return (
    <section>
      <TitleWithInfo as="h1" className="page-title" topic="dataQualityPage">
        Data quality
      </TitleWithInfo>
      <p className="page-lede">
        Free data is sometimes late or wrong. Every night the system checks the stored prices for missing days, odd
        jumps and disagreements between two providers. Problems are listed here, not hidden.
      </p>
      {query.isPending ? (
        <Loading what="the latest audit" />
      ) : query.isError ? (
        query.error instanceof ProblemError && query.error.status === 404 ? (
          <Empty>
            <p>The audit has not run yet. The worker runs it nightly at 07:00 UTC.</p>
          </Empty>
        ) : (
          <ProblemNotice error={query.error} onRetry={() => void query.refetch()} />
        )
      ) : (
        <Report report={query.data} />
      )}
    </section>
  );
}

function Report({ report }: { report: DataQualityReport }) {
  const s = report.summary as {
    window?: [string, string];
    symbols?: number;
    sampled?: string[];
    sample_failures?: number;
    counts?: Record<string, number>;
  };
  const total = Object.values(s.counts ?? {}).reduce((a, b) => a + b, 0);
  return (
    <>
      <p className="verdict">
        {total === 0
          ? "No issues found."
          : `${total} ${total === 1 ? "issue" : "issues"} found.`}
      </p>
      {total > 0 && (
        <p className="muted">Signals for the stocks listed below may rest on wrong prices. Treat them with caution.</p>
      )}
      <p className="muted">
        Audit of {day(report.as_of_date)} over {day(s.window?.[0])} to {day(s.window?.[1])}: {s.symbols ?? 0} stocks,{" "}
        {s.sampled?.length ?? 0} re-fetched from a second provider
        {s.sample_failures ? ` (${s.sample_failures} of those fetches failed)` : ""}.
      </p>
      <dl className="ledger dq-counts">
        {CHECKS.map((c) => (
          <div key={c.check} className="ledger-row">
            <dt>{c.title}</dt>
            <dd className="ledger-value">{s.counts?.[c.check] ?? 0}</dd>
            <dd className="ledger-note">{c.meaning}</dd>
          </div>
        ))}
      </dl>
      {report.issues.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <caption className="visually-hidden">Issues found by the audit</caption>
            <thead>
              <tr>
                <th scope="col">Check</th>
                <th scope="col">Stock</th>
                <th scope="col">Session</th>
                <th scope="col">Detail</th>
              </tr>
            </thead>
            <tbody>
              {report.issues.map((issue) => (
                <tr key={`${issue.check}-${issue.symbol}-${issue.session}`}>
                  <td>{CHECKS.find((c) => c.check === issue.check)?.title ?? issue.check}</td>
                  <th scope="row">
                    <Link to={`/tickers/${issue.symbol}`} className="symbol">
                      {issue.symbol}
                    </Link>
                  </th>
                  <td>{day(issue.session)}</td>
                  <td>{detail(issue)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
