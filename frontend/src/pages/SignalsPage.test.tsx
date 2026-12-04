import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, renderAt, stubApi } from "../test/render";
import { signal, signalList } from "../test/fixtures";
import { SignalsPage } from "./SignalsPage";

afterEach(() => vi.unstubAllGlobals());

const MSFT = signal({ symbol: "MSFT", name: "Microsoft", score: 0.61, direction: "long" });
const AAPL = signal();

test("old signals carry a stale badge with their age in sessions", async () => {
  stubApi({ "GET /v1/signals": () => json(200, signalList([AAPL, MSFT])) });

  renderAt(<SignalsPage />);

  const badge = await screen.findByText("Old data");
  expect(badge.closest("p")).toHaveTextContent("253 trading days behind");
  const rows = screen.getAllByRole("row").slice(1);
  expect(rows.map((r) => within(r).getAllByRole("link")[0]?.textContent)).toEqual(["MSFT", "AAPL"]);
  const aapl = rows[1];
  if (!aapl) throw new Error("expected two rows");
  expect(within(aapl).getByText("3.2%")).toBeInTheDocument(); // VaR as a percentage
});

test("fresh data shows no warning", async () => {
  stubApi({
    "GET /v1/signals": () =>
      json(200, signalList([AAPL], { staleness: { status: "fresh", sessions_behind: 0, expected_session: "2025-11-24" } })),
  });

  renderAt(<SignalsPage />);

  expect(await screen.findByText("Up to date")).toBeInTheDocument();
  expect(screen.queryByText("Old data")).not.toBeInTheDocument();
});

test("the direction filter is sent to the API", async () => {
  const fetchMock = stubApi({ "GET /v1/signals": () => json(200, signalList([MSFT])) });
  renderAt(<SignalsPage />);
  await screen.findByText("MSFT");

  await userEvent.click(screen.getByRole("button", { name: "Looks strong" }));

  await waitFor(() => expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("direction=long"));
  expect(screen.getByRole("button", { name: "Looks strong" })).toHaveAttribute("aria-pressed", "true");
});

test("sorting by symbol reorders the rows", async () => {
  stubApi({ "GET /v1/signals": () => json(200, signalList([MSFT, AAPL])) });
  renderAt(<SignalsPage />);
  await screen.findByText("MSFT");

  await userEvent.click(screen.getByRole("button", { name: "Stock" }));

  const [, first] = screen.getAllByRole("row");
  if (!first) throw new Error("expected a data row");
  expect(within(first).getByRole("link")).toHaveTextContent("AAPL");
});

test("next pages load from the cursor", async () => {
  const fetchMock = stubApi({
    "GET /v1/signals": (request) =>
      new URL(request.url).searchParams.get("cursor") === "page2"
        ? json(200, signalList([AAPL]))
        : json(200, signalList([MSFT], { next_cursor: "page2" })),
  });
  renderAt(<SignalsPage />);
  await screen.findByText("MSFT");

  await userEvent.click(screen.getByRole("button", { name: "Load more" }));

  expect(await screen.findByText("AAPL")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("an API problem is shown, and an empty session explains itself", async () => {
  stubApi({
    "GET /v1/signals": () => json(404, { title: "Not Found", status: 404, detail: "No signals for model 'baseline@1'." }),
  });
  renderAt(<SignalsPage />);

  expect(await screen.findByRole("alert")).toHaveTextContent("No signals for model 'baseline@1'.");
});
