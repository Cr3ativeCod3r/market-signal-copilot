import { NavLink, Outlet } from "react-router-dom";
import { useServerEvents } from "../api/events";
import { ErrorBoundary } from "../components/ErrorBoundary";

const LINKS = [
  { to: "/", label: "Today's signals", hint: "Ratings for 500 US stocks", end: true },
  { to: "/watchlists", label: "Watchlists", hint: "Your lists of stocks", end: false },
  { to: "/backtests", label: "Strategy tests", hint: "How a method did in the past", end: false },
  { to: "/data-quality", label: "Data quality", hint: "Nightly checks of the prices", end: false },
];

export function Shell() {
  const notice = useServerEvents();
  return (
    <div className="shell">
      <header className="shell-side">
        <p className="brand">Market Signal Copilot</p>
        <nav aria-label="Main">
          <ul className="nav">
            {LINKS.map((link) => (
              <li key={link.to}>
                <NavLink to={link.to} end={link.end} className="nav-link">
                  {link.label}
                  <span className="nav-hint" aria-hidden="true">
                    {link.hint}
                  </span>
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <p className="help-hint">
          Not sure what something means? Click the <span className="info info-inline">i</span> next to it.
        </p>
        <p className="disclaimer">
          Educational and research use only. Not investment advice. Free data can be late or wrong.
        </p>
      </header>
      <main className="shell-main">
        <p className="live-notice" role="status" aria-live="polite">
          {notice}
        </p>
        <ErrorBoundary>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
