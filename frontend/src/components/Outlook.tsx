import { OUTLOOK, outlookLabel } from "../lib/glossary";

/** A signal direction in plain words, with a shape so it doesn't rely on color alone. */
export function Outlook({ direction }: { direction: string }) {
  return (
    <span className={`direction direction-${direction}`}>
      <span aria-hidden="true" className="direction-mark">
        {OUTLOOK[direction]?.mark ?? ""}
      </span>
      {outlookLabel(direction)}
    </span>
  );
}
