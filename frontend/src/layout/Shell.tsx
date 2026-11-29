import { NavLink, Outlet } from "react-router-dom";
import { useServerEvents } from "../api/events";
import { ErrorBoundary } from "../components/ErrorBoundary";

const LINKS = [
  { to: "/", label: "Signals", end: true },
  { to: "/watchlists", label: "Watchlists", end: false },
  { to: "/backtests", label: "Backtests", end: false },
  { to: "/data-quality", label: "Data quality", end: false },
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
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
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
