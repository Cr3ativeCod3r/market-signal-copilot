import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Watchlist } from "../api/types";
import { json, renderAt, stubApi } from "../test/render";
import { WatchlistsPage } from "./WatchlistsPage";

afterEach(() => vi.unstubAllGlobals());

function watchlist(version: number, overrides: Partial<Watchlist> = {}): Watchlist {
  return {
    id: 1,
    name: "Tech",
    symbols: ["AAPL", "MSFT"],
    version,
    created_at: "2026-11-29T10:00:00Z",
    updated_at: "2026-11-29T10:00:00Z",
    ...overrides,
  };
}

test("a stale save opens the conflict dialog, and overwriting names the new version", async () => {
  let server = watchlist(1);
  const puts: string[] = [];
  stubApi({
    "GET /v1/watchlists": () => json(200, [server]),
    "GET /v1/watchlists/1": () => json(200, server, { ETag: `"${server.version}"` }),
    "PUT /v1/watchlists/1": async (request) => {
      const ifMatch = request.headers.get("If-Match") ?? "";
      puts.push(ifMatch);
      if (ifMatch !== `"${server.version}"`) {
        return json(412, { title: "Precondition Failed", status: 412, detail: "If-Match does not match the current version." });
      }
      const body = (await request.json()) as { name: string; symbols: string[] };
      server = watchlist(server.version + 1, body);
      return json(200, server, { ETag: `"${server.version}"` });
    },
  });
  renderAt(<WatchlistsPage />, { route: "/?id=1" });
  expect(await screen.findByText("version 1")).toBeInTheDocument();

  // Another tab saves first.
  server = watchlist(2, { name: "Tech giants", symbols: ["AAPL", "MSFT", "NVDA"] });
  // Two "Name" fields: the new-watchlist form, then the editor.
  const editorName = screen.getAllByLabelText("Name")[1];
  if (!editorName) throw new Error("editor not rendered");
  await userEvent.clear(editorName);
  await userEvent.type(editorName, "My tech");
  await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

  const dialog = await screen.findByRole("alertdialog");
  await waitFor(() => expect(dialog).toHaveTextContent("It now reads: Tech giants, AAPL, MSFT, NVDA"));
  expect(dialog).toHaveTextContent("Yours: My tech");

  const overwrite = screen.getByRole("button", { name: "Overwrite with mine" });
  await waitFor(() => expect(overwrite).toBeEnabled());
  await userEvent.click(overwrite);

  await waitFor(() => expect(server.name).toBe("My tech"));
  expect(puts).toEqual(['"1"', '"2"']);
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
});

test("keeping their version drops the local edit", async () => {
  let server = watchlist(1);
  stubApi({
    "GET /v1/watchlists": () => json(200, [server]),
    "GET /v1/watchlists/1": () => json(200, server, { ETag: `"${server.version}"` }),
    "PUT /v1/watchlists/1": () => json(412, { title: "Precondition Failed", status: 412 }),
  });
  renderAt(<WatchlistsPage />, { route: "/?id=1" });
  await screen.findByText("version 1");
  server = watchlist(2, { name: "Renamed elsewhere" });

  await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await userEvent.click(await screen.findByRole("button", { name: "Keep their version" }));

  await waitFor(() => expect(screen.getAllByLabelText("Name")[1]).toHaveValue("Renamed elsewhere"));
});

test("creating a watchlist sends an idempotency key and opens it", async () => {
  const created = watchlist(1, { id: 9, name: "Energy", symbols: ["XOM"] });
  const fetchMock = stubApi({
    "GET /v1/watchlists": () => json(200, []),
    "POST /v1/watchlists": () => json(201, created, { ETag: '"1"' }),
    "GET /v1/watchlists/9": () => json(200, created, { ETag: '"1"' }),
  });
  renderAt(<WatchlistsPage />);
  expect(await screen.findByText(/No watchlists yet/)).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Name"), "Energy");
  await userEvent.type(screen.getByLabelText("Symbols"), "xom");
  await userEvent.click(screen.getByRole("button", { name: "Create watchlist" }));

  expect(await screen.findByText("version 1")).toBeInTheDocument();
  const post = fetchMock.mock.calls.find(([, init]) => (init as RequestInit | undefined)?.method === "POST");
  const init = post?.[1] as RequestInit;
  expect((init.headers as Record<string, string>)["Idempotency-Key"]).toBeTruthy();
  expect(JSON.parse(String(init.body))).toEqual({ name: "Energy", symbols: ["XOM"] });
});
