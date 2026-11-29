import type { Bars, NewsFacts, Signal, SignalList, Ticker, TickerSignal } from "../api/types";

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


export const STALE = { status: "stale", sessions_behind: 253, expected_session: "2026-11-27" } as const;

export function ticker(overrides: Partial<Ticker> = {}): Ticker {
  return {
    symbol: "AAPL",
    name: "Apple Inc.",
    exchange: "NASDAQ",
    sector: "Information Technology",
    is_etf: false,
    sp500_added: "1982-11-30",
    sp500_removed: null,
    data_as_of: "2026-11-25",
    staleness: { status: "delayed", sessions_behind: 1, expected_session: "2026-11-27" },
    ...overrides,
  };
}

export function bars(): Bars {
  return {
    symbol: "AAPL",
    data_as_of: "2025-11-25",
    staleness: { status: "fresh", sessions_behind: 0, expected_session: "2025-11-25" },
    bars: ["2025-11-21", "2025-11-24", "2025-11-25"].map((date, i) => ({
      date,
      open: 270 + i,
      high: 275 + i,
      low: 268 + i,
      close: 272 + i,
      adj_close: 272 + i,
      volume: 1_000_000,
      source: "tiingo",
    })),
  };
}

export function tickerSignal(): TickerSignal {
  return {
    signal: {
      symbol: "AAPL",
      name: "Apple Inc.",
      sector: "Information Technology",
      as_of_date: "2025-11-24",
      model_version: "baseline@1",
      signal_status: "stale",
      signal_sessions_behind: 253,
      direction: "neutral",
      score: 0.2345,
      prob: null,
      incomplete: true,
      last_close: 355.58,
      last_bar_date: "2026-11-25",
      momentum_12_1: 0.1412,
      rsi_14: 60.33,
      volatility_21d: 0.1631,
      news_sentiment: 0,
    },
    risk: {
      symbol: "AAPL",
      as_of_date: "2025-11-24",
      signal_status: "stale",
      signal_sessions_behind: 253,
      last_close: 355.58,
      last_bar_date: "2026-11-25",
      weight: 0,
      vol_forecast: 0.2545,
      vol_source: "model",
      var_confidence: 0.95,
      var_1d: 0.0321,
      cvar_1d: 0.0457,
      stop_price: 260.64,
      stop_distance: 0.0554,
      drawdown_at_stop: 0,
    },
  };
}

export function news(overrides: Partial<NewsFacts> = {}): NewsFacts {
  return {
    symbol: "AAPL",
    since: "2026-11-15T00:00:00Z",
    as_of: "2026-11-29T00:00:00Z",
    article_count: 2,
    positive_count: 1,
    negative_count: 1,
    neutral_count: 0,
    mean_sentiment: 0.2,
    headlines: [
      {
        title: "Apple shares jump after earnings",
        publisher: "Reuters",
        published_at: "2026-11-27T14:00:00Z",
        label: "positive",
        sentiment: 0.8,
      },
      {
        title: "Supplier warns on iPhone demand",
        publisher: null,
        published_at: "2026-11-26T09:00:00Z",
        label: "negative",
        sentiment: -0.4,
      },
    ],
    ...overrides,
  };
}
