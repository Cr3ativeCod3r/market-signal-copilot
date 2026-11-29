import { useQuery } from "@tanstack/react-query";
import { get } from "./client";
import type { Bars, NewsFacts, Ticker, TickerSignal } from "./types";

export function useTicker(symbol: string) {
  return useQuery({
    queryKey: ["ticker", symbol],
    queryFn: ({ signal }) => get<Ticker>(`/v1/tickers/${encodeURIComponent(symbol)}`, undefined, signal),
  });
}

export function useBars(symbol: string) {
  return useQuery({
    queryKey: ["bars", symbol],
    queryFn: ({ signal }) => get<Bars>(`/v1/tickers/${encodeURIComponent(symbol)}/bars`, undefined, signal),
  });
}

export function useTickerSignal(symbol: string, model: string) {
  return useQuery({
    queryKey: ["ticker-signal", symbol, model],
    queryFn: ({ signal }) =>
      get<TickerSignal>(`/v1/tickers/${encodeURIComponent(symbol)}/signal`, { model }, signal),
  });
}

export function useTickerNews(symbol: string, days = 14) {
  return useQuery({
    queryKey: ["ticker-news", symbol, days],
    queryFn: ({ signal }) =>
      get<NewsFacts>(`/v1/tickers/${encodeURIComponent(symbol)}/news`, { days }, signal),
  });
}
