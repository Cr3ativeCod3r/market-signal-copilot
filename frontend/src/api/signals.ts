import { useInfiniteQuery } from "@tanstack/react-query";
import { get } from "./client";
import type { SignalList } from "./types";

export type Direction = "long" | "neutral" | "avoid";

export const MODELS = [
  { id: "baseline@1", label: "Simple rule (past gains + news)" },
  { id: "lgbm@1", label: "Machine learning" },
] as const;

export function useSignals(model: string, direction: Direction | null) {
  return useInfiniteQuery({
    queryKey: ["signals", model, direction],
    queryFn: ({ pageParam, signal }) =>
      get<SignalList>("/v1/signals", { model, direction, cursor: pageParam, limit: 100 }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}
