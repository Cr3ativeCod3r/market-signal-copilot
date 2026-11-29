import { expect, test } from "@playwright/test";
import { blockUnstubbed, json, staleness } from "./api";

const signal = {
  symbol: "AAPL",
  name: "Apple Inc.",
  sector: "Information Technology",
  as_of_date: "2026-11-27",
  model_version: "baseline@1",
  signal_status: "fresh",
  signal_sessions_behind: 0,
  direction: "long",
  score: 0.61,
  prob: null,
  incomplete: false,
  last_close: 278.85,
  last_bar_date: "2026-11-27",
  momentum_12_1: 0.1412,
  rsi_14: 60.33,
  volatility_21d: 0.1631,
  news_sentiment: 0.2,
};
const risk = {
  symbol: "AAPL",
  as_of_date: "2026-11-27",
  signal_status: "fresh",
  signal_sessions_behind: 0,
  last_close: 278.85,
  last_bar_date: "2026-11-27",
  weight: 0.0213,
  vol_forecast: 0.2545,
  vol_source: "model",
  var_confidence: 0.95,
  var_1d: 0.0321,
  cvar_1d: 0.0457,
  stop_price: 263.4,
  stop_distance: 0.0554,
  drawdown_at_stop: 0.0012,
};

function sse(event: string, data: unknown) {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

test("an explanation streams in and marks where each number came from", async ({ page }) => {
  await blockUnstubbed(page);
  await page.route("**/v1/tickers/AAPL", (route) =>
    json(route, 200, {
      symbol: "AAPL",
      name: "Apple Inc.",
      exchange: "NASDAQ",
      sector: "Information Technology",
      is_etf: false,
      sp500_added: null,
      sp500_removed: null,
      data_as_of: "2026-11-27",
      staleness,
    }),
  );
  await page.route("**/v1/tickers/AAPL/bars", (route) =>
    json(route, 200, {
      symbol: "AAPL",
      data_as_of: "2026-11-27",
      staleness,
      bars: ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"].map((date, i) => ({
        date,
        open: 270 + i,
        high: 281 + i,
        low: 268 + i,
        close: 275 + i,
        adj_close: 275 + i,
        volume: 1000,
        source: "tiingo",
      })),
    }),
  );
  await page.route("**/v1/tickers/AAPL/signal**", (route) => json(route, 200, { signal, risk }));
  await page.route("**/v1/tickers/AAPL/news**", (route) =>
    json(route, 200, {
      symbol: "AAPL",
      since: "2026-11-15T00:00:00Z",
      as_of: "2026-11-29T00:00:00Z",
      article_count: 0,
      positive_count: 0,
      negative_count: 0,
      neutral_count: 0,
      mean_sentiment: null,
      headlines: [],
    }),
  );
  await page.route("**/v1/explain", (route) =>
    route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: [
        sse("started", { symbol: "AAPL", model: "ollama", signal_model: "baseline@1", disclaimer: "x" }),
        sse("tool", { name: "get_signal", input: {}, ok: true, error: null, by_service: true }),
        sse("tool", { name: "get_risk", input: {}, ok: true, error: null, by_service: true }),
        sse("token", { text: "{" }),
        sse("explanation", {
          explanation: {
            thesis: "The signal is long with score 0.61 and a suggested weight of 2.13%.",
            risks: ["One-day VaR is 3.21% at 95% confidence."],
            invalidation: ["A move above RSI 70 would mean overbought conditions."],
            stance: "mixed",
          },
          grounding: { grounded: false, checked: 5, ungrounded: ["70"] },
          input_tokens: 900,
          output_tokens: 120,
        }),
      ].join(""),
    }),
  );

  await page.goto("/tickers/AAPL");
  await expect(page.getByRole("img", { name: /Daily candles, 4 sessions/ })).toBeVisible();
  await expect(page.locator(".chart canvas").first()).toBeVisible(); // the real chart library drew
  await page.getByRole("button", { name: "Explain this signal" }).click();

  const note = page.getByRole("article", { name: "Explanation of AAPL" });
  await expect(note).toBeVisible();
  await expect(page.getByText("Read risk and size")).toBeVisible();
  await expect(note.getByText("3.21%")).toHaveAttribute("title", "risk.var_1d = 0.0321");
  await expect(note.getByText("2.13%")).toHaveAttribute("title", "risk.weight = 0.0213");
  await expect(note.locator("mark.unsourced")).toHaveText(/70/);
  await expect(note).toContainText("1 of 5 numbers are not in our data");
});
