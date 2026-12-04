import type { ReactNode } from "react";
import { ProblemError } from "../api/client";

/** What to show while data loads. Text, not a spinner: it says what is coming. */
export function Loading({ what }: { what: string }) {
  return (
    <p className="state state-loading" role="status">
      Loading {what}…
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="state state-empty">{children}</div>;
}

function advice(error: ProblemError): string | null {
  if (error.status === 503 && error.retryAfter !== null) {
    return `Try again in ${error.retryAfter} seconds.`;
  }
  if (error.status >= 500) return "The server failed. Try again, and check the API logs if it persists.";
  return null;
}

/** Shows an API failure as the API described it (RFC 9457 Problem Details). */
export function ProblemNotice({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!(error instanceof ProblemError)) {
    return (
      <div className="state state-error" role="alert">
        <p className="state-title">Can't reach the API</p>
        <p>Check that it is running on port 8000 (`make up`).</p>
        {onRetry && (
          <button type="button" className="button" onClick={onRetry}>
            Try again
          </button>
        )}
      </div>
    );
  }
  const hint = advice(error);
  return (
    <div className="state state-error" role="alert">
      <p className="state-title">
        {error.problem.title} <span className="state-status">{error.status}</span>
      </p>
      {error.problem.detail && <p>{error.problem.detail}</p>}
      {error.problem.errors?.map((e) => (
        <p key={e.loc.join(".")} className="state-field">
          {e.loc.slice(1).join(".")}: {e.msg}
        </p>
      ))}
      {hint && <p>{hint}</p>}
      {onRetry && error.status >= 500 && (
        <button type="button" className="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}
