import { expect, test } from "@playwright/test";
import { blockUnstubbed, json } from "./api";

test("a double click on Run backtest sends one request with one idempotency key", async ({ page }) => {
  await blockUnstubbed(page);
  const keys: string[] = [];
  const queued = {
    id: 42,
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
  };
  await page.route("**/v1/backtests", async (route) => {
    keys.push(route.request().headers()["idempotency-key"] ?? "");
    await new Promise((resolve) => setTimeout(resolve, 400)); // a slow server makes double clicks likely
    await json(route, 202, queued, { Location: "/v1/backtests/42" });
  });
  await page.route("**/v1/backtests/42", (route) => json(route, 200, queued));

  await page.goto("/backtests");
  await page.getByLabel("Snapshot id").fill("eaf9b5dcd62528a3");
  await page.getByRole("button", { name: "Run backtest" }).dblclick();

  await expect(page.getByText("Backtest #42: Queued")).toBeVisible();
  // Disabling the button alone let both clicks through in a real browser;
  // the form now drops the second synchronously.
  expect(keys).toHaveLength(1);
  expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
});
