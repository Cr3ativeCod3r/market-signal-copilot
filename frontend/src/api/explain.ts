import { toProblem } from "./client";

export interface Explanation {
  thesis: string;
  risks: string[];
  invalidation: string[];
  stance: "supports" | "mixed" | "contradicts";
}

export interface Grounding {
  grounded: boolean;
  checked: number;
  ungrounded: string[];
}

export type ExplainEvent =
  | { event: "started"; data: { symbol: string; model: string; signal_model: string; disclaimer: string } }
  | {
      event: "tool";
      data: { name: string; input: Record<string, unknown>; ok: boolean; error: string | null; by_service: boolean };
    }
  | { event: "token"; data: { text: string } }
  | { event: "retry"; data: { reason: string } }
  | {
      event: "explanation";
      data: { explanation: Explanation; grounding: Grounding; input_tokens: number; output_tokens: number };
    }
  | { event: "error"; data: { code: string; detail: string; retryable: boolean } };

/** Split an SSE body into events. Returns parsed events and the unfinished tail. */
export function parseSse(buffer: string): { events: ExplainEvent[]; rest: string } {
  const events: ExplainEvent[] = [];
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let name = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (data.length) events.push({ event: name, data: JSON.parse(data.join("\n")) } as ExplainEvent);
  }
  return { events, rest };
}

/**
 * POST /v1/explain and hand each server-sent event to `onEvent` as it arrives.
 * EventSource can't POST, so this reads the response stream itself.
 * A refusal before the stream starts (404, 422, 503 when the model is busy)
 * throws a ProblemError.
 */
export async function streamExplanation(
  symbol: string,
  question: string | null,
  onEvent: (event: ExplainEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const init: RequestInit = {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ symbol, question: question || null }),
  };
  if (signal) init.signal = signal;
  const response = await fetch("/v1/explain", init);
  if (!response.ok) throw await toProblem(response);
  if (!response.body) throw new Error("The response has no body to stream.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    const parsed = parseSse(buffer + value);
    buffer = parsed.rest;
    parsed.events.forEach(onEvent);
  }
  parseSse(`${buffer}\n\n`).events.forEach(onEvent);
}
