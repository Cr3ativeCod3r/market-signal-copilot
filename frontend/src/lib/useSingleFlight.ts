import { useCallback, useRef } from "react";

/**
 * Lets an action start only when the previous one has finished.
 *
 * Disabling a button isn't enough: a double click delivers both events
 * before React re-renders the button as disabled. A ref is checked and set
 * synchronously, so the second event is dropped. The idempotency key still
 * protects the server if something gets through (it did, in the E2E test
 * that found this).
 */
export function useSingleFlight(): (start: (done: () => void) => void) => void {
  const busy = useRef(false);
  return useCallback((start) => {
    if (busy.current) return;
    busy.current = true;
    start(() => {
      busy.current = false;
    });
  }, []);
}
