import { screen, within } from "@testing-library/react";
import { json, renderAt, stubApi } from "../test/render";
import { DataQualityPage } from "./DataQualityPage";

afterEach(() => vi.unstubAllGlobals());

const REPORT = {
  run_id: 1,
  as_of_date: "2026-11-27",
  checked_at: "2026-11-28T07:00:00Z",
  summary: {
    window: ["2026-10-30", "2026-11-27"],
    symbols: 3,
    sampled: ["AAPL", "MSFT", "SPY"],
    sample_failures: 1,
    counts: { missing_session: 1, price_jump: 1, source_divergence: 1 },
  },
  issues: [
    { check: "missing_session", symbol: "AAPL", session: "2026-11-27", detail: {} },
    { check: "price_jump", symbol: "SPL", session: "2026-11-20", detail: { move: -0.5, prev: 100 } },
    { check: "source_divergence", symbol: "MSFT", session: "2026-11-26", detail: { tiingo: 100, yfinance: 101, gap: 0.01 } },
  ],
};

test("audit results are listed with what each check means", async () => {
  stubApi({ "GET /v1/admin/data-quality": () => json(200, REPORT) });

  renderAt(<DataQualityPage />);

  expect(await screen.findByText("3 issues found.")).toBeInTheDocument();
  expect(screen.getByText(/3 stocks, 3 re-fetched from a second provider \(1 of those fetches failed\)/)).toBeInTheDocument();
  const rows = screen.getAllByRole("row").slice(1);
  expect(within(rows[1] as HTMLElement).getByText("moved -50.0%")).toBeInTheDocument();
  expect(within(rows[2] as HTMLElement).getByText("tiingo 100 vs yfinance 101, 1.00% apart")).toBeInTheDocument();
});

test("before the first audit the screen says when it runs", async () => {
  stubApi({
    "GET /v1/admin/data-quality": () =>
      json(404, { title: "Not Found", status: 404, detail: "The data quality audit has not run yet." }),
  });

  renderAt(<DataQualityPage />);

  expect(await screen.findByText(/runs it nightly at 07:00 UTC/)).toBeInTheDocument();
});
