import type { components } from "./schema";

/** Names for the API's schemas, generated from openapi.json (`npm run api:types`). */
type Schemas = components["schemas"];

export type Signal = Schemas["Signal"];
export type SignalList = Schemas["SignalList"];
export type Risk = Schemas["Risk"];
export type Staleness = Schemas["Staleness"];
export type Ticker = Schemas["Ticker"];
export type Bars = Schemas["Bars"];
export type Bar = Schemas["Bar"];
export type Watchlist = Schemas["Watchlist"];
export type WatchlistIn = Schemas["WatchlistIn"];
export type BacktestCreate = Schemas["BacktestCreate"];
export type BacktestDetail = Schemas["BacktestDetail"];
export type BacktestComparison = Schemas["BacktestComparison"];
export type DataQualityReport = Schemas["DataQualityReport"];
export type DataQualityIssue = Schemas["DataQualityIssue"];
export type TickerSignal = Schemas["TickerSignal"];
export type SignalFacts = Schemas["SignalFacts"];
export type RiskFacts = Schemas["RiskFacts"];
export type NewsFacts = Schemas["NewsFacts"];
export type HeadlineFacts = Schemas["HeadlineFacts"];
