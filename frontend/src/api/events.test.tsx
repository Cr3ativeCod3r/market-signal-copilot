import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { createQueryClient } from "../App";
import { useServerEvents } from "./events";

class FakeEventSource {
  static last: FakeEventSource | null = null;
  readonly url: string;
  closed = false;
  private listeners = new Map<string, (event: MessageEvent<string>) => void>();

  constructor(url: string) {
    this.url = url;
    FakeEventSource.last = this;
  }

  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.set(type, listener);
  }

  removeEventListener(type: string) {
    this.listeners.delete(type);
  }

  close() {
    this.closed = true;
  }

  emit(type: string, data: string) {
    this.listeners.get(type)?.(new MessageEvent(type, { data }));
  }
}

function Probe() {
  return <p>{useServerEvents() ?? "quiet"}</p>;
}

afterEach(() => vi.unstubAllGlobals());

test("a signals_updated event refetches signal queries and says so", async () => {
  vi.stubGlobal("EventSource", FakeEventSource);
  const client = createQueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const { unmount } = render(
    <QueryClientProvider client={client}>
      <Probe />
    </QueryClientProvider>,
  );
  const source = FakeEventSource.last;
  expect(source?.url).toBe("/v1/events");

  act(() => source?.emit("signals_updated", '{"as_of_date":"2026-11-27","created_at":"x"}'));

  expect(await screen.findByText("New signals for Nov 27, 2026. The page has been refreshed.")).toBeInTheDocument();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["signals"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["ticker-signal"] });

  act(() => source?.emit("signals_updated", '{"as_of_date":"2026-11-27"}')); // at least once: a repeat is harmless
  expect(invalidate).toHaveBeenCalledTimes(8);

  unmount();
  expect(source?.closed).toBe(true);
});
