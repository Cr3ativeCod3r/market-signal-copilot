import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { createQueryClient } from "../App";

/** Render a screen with a fresh query cache, at a route, as the app would. */
export function renderAt(ui: ReactElement, { path = "/", route = "/" } = {}) {
  const client = createQueryClient();
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={ui} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Stub fetch with a handler per "METHOD /path" (query string ignored). */
export function stubApi(
  routes: Record<string, (request: Request) => Response | Promise<Response>>,
): ReturnType<typeof vi.fn> {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    // Drop the AbortSignal: jsdom's and Node's signal classes don't mix in Request.
    const { signal: _signal, ...rest } = init ?? {};
    void _signal;
    const request = new Request(new URL(String(input), "http://test"), rest);
    const key = `${request.method} ${new URL(request.url).pathname}`;
    const handler = routes[key];
    if (!handler) return json(404, { title: "Not Found", status: 404, detail: `No stub for ${key}` });
    return handler(request);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

export function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}
