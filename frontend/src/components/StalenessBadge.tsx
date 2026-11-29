import type { Staleness } from "../api/types";
import { day } from "../lib/format";

const LABEL: Record<string, string> = {
  fresh: "Up to date",
  delayed: "One session behind",
  stale: "Stale data",
  missing: "No data",
};

/**
 * How old the data is, in NYSE sessions. Stale data is shown as stale
 * instead of being passed off as today's (DDIA ch. 13: timeliness can
 * lag, as long as it is visible).
 */
export function StalenessBadge({ staleness, dataAsOf }: { staleness: Staleness; dataAsOf: string | null }) {
  const behind = staleness.sessions_behind;
  const detail =
    staleness.status === "missing"
      ? "Nothing stored for this view yet."
      : `Data as of ${day(dataAsOf)}${behind ? `, ${behind} ${behind === 1 ? "session" : "sessions"} behind` : ""}. Last closed session: ${day(staleness.expected_session)}.`;
  return (
    <p className={`staleness staleness-${staleness.status}`} role="status">
      <strong>{LABEL[staleness.status] ?? staleness.status}</strong> {detail}
    </p>
  );
}
