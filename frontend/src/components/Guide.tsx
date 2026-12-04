import { useState, type ReactNode } from "react";

/**
 * A short "how to read this page" box for first-time users. Open by
 * default; once someone closes it, it stays closed on that device.
 */
export function Guide({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  const storageKey = `guide:${id}`;
  const [open, setOpen] = useState(() => {
    try {
      return window.localStorage.getItem(storageKey) !== "closed";
    } catch {
      return true; // storage blocked (private mode): just show it
    }
  });

  return (
    <details
      className="guide"
      open={open}
      onToggle={(event) => {
        const next = event.currentTarget.open;
        setOpen(next);
        try {
          window.localStorage.setItem(storageKey, next ? "open" : "closed");
        } catch {
          // Remembering is a nicety; nothing to do if storage is unavailable.
        }
      }}
    >
      <summary>{title}</summary>
      <div className="guide-body">{children}</div>
    </details>
  );
}
