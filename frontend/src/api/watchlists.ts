import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, request, type ApiResponse } from "./client";
import type { Watchlist, WatchlistIn } from "./types";

export function useWatchlists() {
  return useQuery({
    queryKey: ["watchlists"],
    queryFn: ({ signal }) => get<Watchlist[]>("/v1/watchlists", undefined, signal),
  });
}

/** The watchlist and its ETag: the version an update must name in If-Match. */
export function useWatchlist(id: number | null) {
  return useQuery({
    queryKey: ["watchlist", id],
    queryFn: ({ signal }) => request<Watchlist>(`/v1/watchlists/${id}`, { signal }),
    enabled: id !== null,
  });
}

export function useCreateWatchlist(idempotencyKey: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: WatchlistIn) =>
      (
        await request<Watchlist>("/v1/watchlists", {
          method: "POST",
          body,
          headers: { "Idempotency-Key": idempotencyKey },
        })
      ).data,
    onSuccess: () => void client.invalidateQueries({ queryKey: ["watchlists"] }),
  });
}

export function useSaveWatchlist(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ body, etag }: { body: WatchlistIn; etag: string }) =>
      request<Watchlist>(`/v1/watchlists/${id}`, { method: "PUT", body, headers: { "If-Match": etag } }),
    onSuccess: (saved: ApiResponse<Watchlist>) => {
      client.setQueryData(["watchlist", id], saved);
      void client.invalidateQueries({ queryKey: ["watchlists"] });
    },
  });
}

export function useDeleteWatchlist(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (etag: string) => request<null>(`/v1/watchlists/${id}`, { method: "DELETE", headers: { "If-Match": etag } }),
    onSuccess: () => {
      client.removeQueries({ queryKey: ["watchlist", id] });
      void client.invalidateQueries({ queryKey: ["watchlists"] });
    },
  });
}
