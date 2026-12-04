import type { Staleness } from "../api/types";
import { day } from "../lib/format";
import { InfoTip } from "./InfoTip";

const LABEL: Record<string, string> = {
  fresh: "Up to date",
  delayed: "One trading day behind",
  stale: "Old data",
  missing: "No data",
};

function days(n: number): string {
  return `${n} trading ${n === 1 ? "day" : "days"}`;
}

/**
 * How old the data is, in NYSE sessions. Stale data is shown as stale
 * instead of being passed off as today's (DDIA ch. 13: timeliness can
 * lag, as long as it is visible).
 */
export function StalenessBadge({ staleness, dataAsOf }: { staleness: Staleness; dataAsOf: string | null }) {
  const behind = staleness.sessions_behind;
  const detail =
    staleness.status === "missing"
      ? "Nothing has been stored for this view yet."
      : `Figures are from ${day(dataAsOf)}${behind ? `, ${days(behind)} behind` : ""}. Latest trading day: ${day(staleness.expected_session)}.`;
  return (
    <div className={`staleness staleness-${staleness.status}`}>
      <p role="status">
        <strong>{LABEL[staleness.status] ?? staleness.status}</strong> {detail}
        {staleness.status === "stale" && " These numbers describe that earlier day, not today."}
      </p>
      <InfoTip topic="freshness" />
    </div>
  );
}
