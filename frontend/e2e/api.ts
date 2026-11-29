import type { Page, Route } from "@playwright/test";

export function json(route: Route, status: number, body: unknown, headers: Record<string, string> = {}) {
  return route.fulfill({ status, contentType: "application/json", headers, body: JSON.stringify(body) });
}

/** Refuse anything a test didn't stub, so a missing stub fails loudly. */
export async function blockUnstubbed(page: Page) {
  await page.route("**/v1/**", (route) =>
    json(route, 404, { title: "Not Found", status: 404, detail: `No stub for ${route.request().url()}` }),
  );
  await page.route("**/v1/events", (route) => route.fulfill({ status: 204, body: "" }));
}

export const staleness = { status: "fresh", sessions_behind: 0, expected_session: "2026-11-27" };
