import type { Signal, SignalList } from "../api/types";

export function signal(overrides: Partial<Signal> = {}): Signal {
  return {
    symbol: "AAPL",
    name: "Apple Inc.",
    sector: "Information Technology",
    direction: "neutral",
    score: 0.2345,
    prob: null,
    incomplete: false,
    last_close: 355.58,
    last_bar_date: "2026-11-25",
    computed_at: "2026-11-26T22:00:00Z",
    risk: {
      weight: 0,
      vol_forecast: 0.2545,
      vol_source: "model",
      var_confidence: 0.95,
      var: 0.0321,
      cvar: 0.0457,
      stop_price: 260.64,
      stop_distance: 0.0554,
      drawdown_at_stop: 0,
    },
    ...overrides,
  };
}

export function signalList(items: Signal[], overrides: Partial<SignalList> = {}): SignalList {
  return {
    as_of_date: "2025-11-24",
    model_version: "baseline@1",
    items,
    next_cursor: null,
    data_as_of: "2025-11-24",
    staleness: { status: "stale", sessions_behind: 253, expected_session: "2026-11-27" },
    disclaimer: "Educational and research use only. Not investment advice.",
    ...overrides,
  };
}
