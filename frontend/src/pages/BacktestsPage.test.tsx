import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BacktestDetail } from "../api/types";
import { json, renderAt, stubApi } from "../test/render";
import { BacktestsPage } from "./BacktestsPage";

afterEach(() => vi.unstubAllGlobals());

function detail(overrides: Partial<BacktestDetail> = {}): BacktestDetail {
  return {
    id: 7,
    status: "queued",
    snapshot_id: "eaf9b5dcd62528a3",
    strategy: "lgbm",
    top_n: 10,
    seed: 0,
    backtest_run_id: null,
    error: null,
    attempts: 0,
    created_at: "2026-11-29T10:00:00Z",
    updated_at: "2026-11-29T10:00:00Z",
    result: null,
    ...overrides,
  };
}

const FINISHED = detail({
  status: "succeeded",
  backtest_run_id: 1,
  result: {
    run_id: 1,
    cache_key: "k",
    code_version: "backtest@1",
    config: { strategy: "lgbm", top_n: 10 },
    metrics: {
      benchmark_symbol: "SPY",
      strategy: { cagr: 0.0956, sharpe: 0.6475, max_drawdown: -0.3562 },
      benchmark: { cagr: 0.1342, sharpe: 0.81, max_drawdown: -0.3372 },
      excess_cagr: -0.0386,
      oos_start: "2015-01-09",
      oos_end: "2025-11-24",
    },
  },
});

async function fillForm() {
  await userEvent.type(screen.getByLabelText("Snapshot id"), "eaf9b5dcd62528a3");
}

test("a double click sends one request, with an idempotency key", async () => {
  let release: () => void = () => undefined;
  const fetchMock = stubApi({
    "POST /v1/backtests": () =>
      new Promise((resolve) => {
        release = () => resolve(json(202, detail()));
      }),
    "GET /v1/backtests/7": () => json(200, detail()),
  });
  renderAt(<BacktestsPage />);
  await fillForm();

  const submit = screen.getByRole("button", { name: "Run backtest" });
  await userEvent.dblClick(submit);
  release();

  await screen.findByText(/Backtest #7: Queued/);
  const posts = fetchMock.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === "POST");
  expect(posts).toHaveLength(1);
  const headers = (posts[0]?.[1] as RequestInit).headers as Record<string, string>;
  expect(headers["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
});

test("a retry after a failure sends the same key", async () => {
  let calls = 0;
  const fetchMock = stubApi({
    "POST /v1/backtests": () =>
      ++calls === 1
        ? json(503, { title: "Service Unavailable", status: 503, detail: "Database unavailable." })
        : json(202, detail()),
    "GET /v1/backtests/7": () => json(200, detail()),
  });
  renderAt(<BacktestsPage />);
  await fillForm();

  await userEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Database unavailable.");
  await userEvent.click(screen.getByRole("button", { name: "Run backtest" }));

  await screen.findByText(/Backtest #7/);
  const keys = fetchMock.mock.calls
    .filter(([, init]) => (init as RequestInit | undefined)?.method === "POST")
    .map(([, init]) => ((init as RequestInit).headers as Record<string, string>)["Idempotency-Key"]);
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
});

test("a finished run is shown next to the benchmark, trailing included", async () => {
  stubApi({ "GET /v1/backtests/7": () => json(200, FINISHED) });

  renderAt(<BacktestsPage />, { route: "/?id=7" });

  expect(await screen.findByText("After costs the strategy trailed SPY by 3.9% a year.")).toBeInTheDocument();
  const row = screen.getByRole("row", { name: /Annual return/ });
  expect(row).toHaveTextContent("9.6%");
  expect(row).toHaveTextContent("13.4%");
});

test("an unfinished run is polled until it finishes", async () => {
  let polls = 0;
  stubApi({ "GET /v1/backtests/7": () => json(200, ++polls < 2 ? detail({ status: "running" }) : FINISHED) });

  renderAt(<BacktestsPage />, { route: "/?id=7" });

  expect(await screen.findByText(/Running/)).toBeInTheDocument();
  await waitFor(() => expect(screen.getByText(/trailed SPY/)).toBeInTheDocument(), { timeout: 4000 });
});
