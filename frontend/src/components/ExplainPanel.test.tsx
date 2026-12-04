import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { tickerSignal } from "../test/fixtures";
import { ExplainPanel } from "./ExplainPanel";

afterEach(() => vi.unstubAllGlobals());

const NOTE = {
  thesis: "The signal is neutral with score 0.2345, and 253 sessions have closed since.",
  risks: ["One-day VaR is 3.21% at 95% confidence."],
  invalidation: ["RSI above 70 would signal overbought conditions."],
  stance: "mixed",
};

function sse(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

/** A /v1/explain response whose chunks the test releases one at a time. */
function controllableStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  const encoder = new TextEncoder();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } })),
  );
  return {
    send: (chunk: string) => controller.enqueue(encoder.encode(chunk)),
    close: () => controller.close(),
  };
}

function renderPanel() {
  const facts = tickerSignal();
  render(<ExplainPanel symbol="AAPL" sources={{ signal: facts.signal, risk: facts.risk }} />);
}

test("the stream renders step by step, then a note with provenance marks", async () => {
  const stream = controllableStream();
  renderPanel();

  await userEvent.click(screen.getByRole("button", { name: "Explain this signal" }));
  stream.send(sse("started", { symbol: "AAPL", model: "ollama", signal_model: "baseline@1", disclaimer: "x" }));
  stream.send(sse("tool", { name: "get_signal", input: {}, ok: true, error: null, by_service: true }));

  expect(await screen.findByText("Read the signal")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Explaining…" })).toBeDisabled();

  stream.send(sse("token", { text: '{"thesis": "The' }));
  expect(await screen.findByText(/Writing the note \(15 characters so far\)/)).toBeInTheDocument();

  stream.send(
    sse("explanation", {
      explanation: NOTE,
      grounding: { grounded: false, checked: 5, ungrounded: ["70"] },
      input_tokens: 900,
      output_tokens: 120,
    }),
  );
  stream.close();

  const note = await screen.findByRole("article", { name: "Explanation of AAPL" });
  expect(within(note).getByText("0.2345")).toHaveAttribute("title", "signal.score = 0.2345");
  expect(within(note).getByText("3.21%")).toHaveAttribute("title", "risk.var_1d = 0.0321");
  const invented = within(note).getByText("70");
  expect(invented.tagName).toBe("MARK");
  expect(invented).toHaveClass("unsourced");
  expect(note).toHaveTextContent("1 of 5 numbers are not in our data");
  expect(screen.getByRole("button", { name: "Explain this signal" })).toBeEnabled();
});

test("a busy model answers 503 and the panel says when to retry", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(JSON.stringify({ title: "Service Unavailable", status: 503, detail: "The explanation model is busy." }), {
          status: 503,
          headers: { "Retry-After": "20" },
        }),
    ),
  );
  renderPanel();

  await userEvent.click(screen.getByRole("button", { name: "Explain this signal" }));

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The explanation model is busy.");
  expect(alert).toHaveTextContent("Try again in 20 seconds.");
});

test("an error event mid-stream is shown with whether to retry", async () => {
  const stream = controllableStream();
  renderPanel();

  await userEvent.click(screen.getByRole("button", { name: "Explain this signal" }));
  stream.send(sse("error", { code: "llm_timeout", detail: "The language model failed: read timed out", retryable: true }));
  stream.close();

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("read timed out");
  expect(alert).toHaveTextContent("This can work on a second try.");
});
