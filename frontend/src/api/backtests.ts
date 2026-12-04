import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, request } from "./client";
import type { BacktestComparison, BacktestCreate, BacktestDetail } from "./types";

const UNFINISHED = new Set(["queued", "running"]);

/** A new key per form: a retry or a double click sends the same one (DDIA ch. 13). */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export function useCreateBacktest(idempotencyKey: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: BacktestCreate) =>
      (
        await request<BacktestDetail>("/v1/backtests", {
          method: "POST",
          body,
          headers: { "Idempotency-Key": idempotencyKey },
        })
      ).data,
    onSuccess: (created) => client.setQueryData(["backtest", created.id], created),
  });
}

export function useBacktest(id: number | null) {
  return useQuery({
    queryKey: ["backtest", id],
    queryFn: ({ signal }) => get<BacktestDetail>(`/v1/backtests/${id}`, undefined, signal),
    enabled: id !== null,
    // The worker runs it: poll until it finishes, then stop.
    refetchInterval: (query) => (query.state.data && UNFINISHED.has(query.state.data.status) ? 2000 : false),
  });
}

export function useComparison(a: number | null, b: number | null) {
  return useQuery({
    queryKey: ["backtest-compare", a, b],
    queryFn: ({ signal }) => get<BacktestComparison>("/v1/backtests/compare", { a, b }, signal),
    enabled: a !== null && b !== null,
  });
}
