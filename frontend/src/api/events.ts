import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { day } from "../lib/format";

/** Queries that a new set of signals makes stale. */
const SIGNAL_QUERIES = [["signals"], ["ticker-signal"], ["ticker"], ["bars"]];

/**
 * Listen to GET /v1/events and refetch what changed.
 *
 * The browser's EventSource reconnects on its own and sends Last-Event-ID,
 * and the server tails its outbox from there, so a dropped connection misses
 * nothing. Delivery is at least once: a repeated event just refetches again,
 * which is harmless (DDIA ch. 12).
 */
export function useServerEvents(): string | null {
  const client = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    const source = new EventSource("/v1/events");
    const onSignals = (event: MessageEvent<string>) => {
      let asOf: string | null = null;
      try {
        asOf = (JSON.parse(event.data) as { as_of_date?: string }).as_of_date ?? null;
      } catch {
        // A malformed payload still means "something changed".
      }
      for (const queryKey of SIGNAL_QUERIES) void client.invalidateQueries({ queryKey });
      setNotice(asOf ? `New signals for ${day(asOf)}. The page has been refreshed.` : "New signals arrived.");
    };
    source.addEventListener("signals_updated", onSignals);
    return () => {
      source.removeEventListener("signals_updated", onSignals);
      source.close();
    };
  }, [client]);

  return notice;
}
