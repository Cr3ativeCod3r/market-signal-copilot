import { ProblemError, get, request, shouldRetry } from "./client";

function respond(status: number, body: unknown, headers: Record<string, string> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status, headers })),
  );
}

afterEach(() => vi.unstubAllGlobals());

test("problem details become a typed error", async () => {
  respond(404, { type: "about:blank", title: "Not Found", status: 404, detail: "Unknown symbol 'NOPE'." });

  const error = await get("/v1/tickers/NOPE").catch((e: unknown) => e);

  expect(error).toBeInstanceOf(ProblemError);
  expect((error as ProblemError).status).toBe(404);
  expect((error as ProblemError).message).toBe("Unknown symbol 'NOPE'.");
});

test("retry-after from a shed request is kept", async () => {
  respond(503, { title: "Service Unavailable", status: 503, detail: "busy" }, { "Retry-After": "20" });

  const error = (await get("/v1/explain").catch((e: unknown) => e)) as ProblemError;

  expect(error.retryAfter).toBe(20);
});

test("query params skip empty values and the etag is returned", async () => {
  const fetchMock = vi.fn(async () => new Response("{}", { status: 200, headers: { ETag: '"3"' } }));
  vi.stubGlobal("fetch", fetchMock);

  const { etag } = await request("/v1/signals", { query: { model: "baseline@1", cursor: undefined, as_of: "" } });

  expect(fetchMock).toHaveBeenCalledWith("/v1/signals?model=baseline%401", expect.anything());
  expect(etag).toBe('"3"');
});

test("client errors are not retried, server errors are", () => {
  const notFound = new ProblemError({ title: "Not Found", status: 404 });
  const unavailable = new ProblemError({ title: "Service Unavailable", status: 503 });

  expect(shouldRetry(0, notFound)).toBe(false);
  expect(shouldRetry(0, unavailable)).toBe(true);
  expect(shouldRetry(2, unavailable)).toBe(false);
});
