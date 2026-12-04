import { screen } from "@testing-library/react";
import { json, renderAt, stubApi } from "../test/render";
import { bars, news, ticker, tickerSignal } from "../test/fixtures";
import { TickerPage } from "./TickerPage";

// lightweight-charts draws on canvas, which jsdom lacks: check what it is given instead.
vi.mock("../components/CandleChart", () => ({
  CandleChart: (props: { bars: unknown[]; signalDate: string | null; stopPrice: number | null }) => (
    <div data-testid="chart">
      {props.bars.length} bars, signal {props.signalDate}, stop {props.stopPrice}
    </div>
  ),
}));

afterEach(() => vi.unstubAllGlobals());

function api(overrides: Record<string, () => Response> = {}) {
  return stubApi({
    "GET /v1/tickers/AAPL": () => json(200, ticker()),
    "GET /v1/tickers/AAPL/bars": () => json(200, bars()),
    "GET /v1/tickers/AAPL/signal": () => json(200, tickerSignal()),
    "GET /v1/tickers/AAPL/news": () => json(200, news()),
    ...overrides,
  });
}

test("the ticker page shows the chart with the signal and stop, and the news", async () => {
  api();

  renderAt(<TickerPage />, { path: "/tickers/:symbol", route: "/tickers/aapl" });

  expect(await screen.findByRole("heading", { name: /AAPL/ })).toBeInTheDocument();
  expect(await screen.findByTestId("chart")).toHaveTextContent("3 bars, signal 2025-11-24, stop 260.64");
  expect(await screen.findByText("Apple shares jump after earnings")).toBeInTheDocument();
  expect(screen.getByText(/2 articles since/)).toHaveTextContent("1 positive, 1 negative");
  expect(screen.getByText("One trading day behind")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "In plain words" })).toBeInTheDocument();
});

test("an unknown symbol shows the API's answer", async () => {
  stubApi({
    "GET /v1/tickers/NOPE": () => json(404, { title: "Not Found", status: 404, detail: "Unknown symbol 'NOPE'." }),
  });

  renderAt(<TickerPage />, { path: "/tickers/:symbol", route: "/tickers/NOPE" });

  expect(await screen.findByRole("alert")).toHaveTextContent("Unknown symbol 'NOPE'.");
});

test("no news is explained, not left blank", async () => {
  api({ "GET /v1/tickers/AAPL/news": () => json(200, news({ article_count: 0, headlines: [] })) });

  renderAt(<TickerPage />, { path: "/tickers/:symbol", route: "/tickers/AAPL" });

  expect(await screen.findByText(/No scored news since/)).toBeInTheDocument();
});
