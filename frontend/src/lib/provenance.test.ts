import { parseSse } from "../api/explain";
import { facts, findSource, segments } from "./provenance";

const known = facts({
  signal: { score: 0.2345, as_of_date: "2025-11-24", signal_sessions_behind: 253 },
  risk: { var_1d: 0.0321, stop_price: 260.64, excess: -0.0488 },
});

function source(text: string): string | null {
  const segment = segments(text).find((s) => s.kind === "number");
  if (!segment) throw new Error(`no number in ${text}`);
  return findSource(segment, known)?.path ?? null;
}

test("numbers are traced the way the server's grounding check traces them", () => {
  expect(source("score 0.2345")).toBe("signal.score");
  expect(source("about 0.23")).toBe("signal.score"); // rounded to the shown decimals
  expect(source("VaR of 3.21%")).toBe("risk.var_1d"); // a fraction quoted as a percentage
  expect(source("a stop at $260.64")).toBe("risk.stop_price");
  expect(source("trailed by 4.88%")).toBe("risk.excess"); // sign dropped in words
  expect(source("from 2025-11-24")).toBe("signal.as_of_date");
  expect(source("253 sessions")).toBe("signal.signal_sessions_behind");
  expect(source("a target of 420")).toBeNull();
});

test("text keeps its words between numbers", () => {
  const parts = segments("VaR 3.2% and stop $260.64.");

  expect(parts.map((p) => p.text)).toEqual(["VaR ", "3.2%", " and stop ", "$260.64", "."]);
});

test("an SSE stream split mid-event is reassembled", () => {
  const first = parseSse('event: tool\ndata: {"name":"get_signal"}\n\nevent: tok');
  const second = parseSse(`${first.rest}en\ndata: {"text":"{\\"th"}\n\n`);

  expect(first.events).toEqual([{ event: "tool", data: { name: "get_signal" } }]);
  expect(second.events).toEqual([{ event: "token", data: { text: '{"th' } }]);
  expect(second.rest).toBe("");
});
