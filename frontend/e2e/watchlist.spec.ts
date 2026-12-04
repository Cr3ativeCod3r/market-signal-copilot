import { expect, test } from "@playwright/test";
import { blockUnstubbed, json } from "./api";

test("saving over someone else's change opens a conflict dialog, and overwriting names the new version", async ({
  page,
}) => {
  await blockUnstubbed(page);
  let server = { id: 1, name: "Tech", symbols: ["AAPL", "MSFT"], version: 1, created_at: "x", updated_at: "x" };
  const ifMatch: string[] = [];
  await page.route("**/v1/watchlists", (route) => json(route, 200, [server]));
  await page.route("**/v1/watchlists/1", async (route) => {
    const request = route.request();
    if (request.method() === "GET") return json(route, 200, server, { ETag: `"${server.version}"` });
    const sent = request.headers()["if-match"] ?? "";
    ifMatch.push(sent);
    if (sent !== `"${server.version}"`) {
      return json(route, 412, { title: "Precondition Failed", status: 412, detail: "If-Match does not match." });
    }
    server = { ...server, ...(request.postDataJSON() as object), version: server.version + 1 };
    return json(route, 200, server, { ETag: `"${server.version}"` });
  });

  await page.goto("/watchlists?id=1");
  await expect(page.getByText("version 1")).toBeVisible();

  // Another tab saves first.
  server = { ...server, name: "Tech giants", symbols: ["AAPL", "MSFT", "NVDA"], version: 2 };
  const editor = page.locator(".editor");
  await editor.getByLabel("Name").fill("My tech");
  await editor.getByRole("button", { name: "Save changes" }).click();

  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("It now reads: Tech giants, AAPL, MSFT, NVDA");
  await dialog.getByRole("button", { name: "Overwrite with mine" }).click();

  await expect(page.getByText("version 3")).toBeVisible();
  expect(ifMatch).toEqual(['"1"', '"2"']);
});
