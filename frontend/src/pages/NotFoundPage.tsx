import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="state state-empty">
      <h1 className="page-title">No such page</h1>
      <p>
        <Link to="/">Go to today's signals</Link>
      </p>
    </div>
  );
}
