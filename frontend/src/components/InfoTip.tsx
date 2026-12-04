import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { GLOSSARY, type GlossaryEntry, type GlossaryKey } from "../lib/glossary";

interface Position {
  left: number;
  top?: number;
  bottom?: number;
}

const WIDTH = 340;
const GAP = 6;
/** Room the panel needs below its button before it opens upwards instead. */
const ROOM_BELOW = 260;

function place(button: HTMLElement): Position {
  const r = button.getBoundingClientRect();
  const width = Math.min(WIDTH, window.innerWidth - 16);
  const left = Math.max(8, Math.min(r.left - 12, window.innerWidth - width - 8));
  return window.innerHeight - r.bottom < ROOM_BELOW && r.top > ROOM_BELOW
    ? { left, bottom: window.innerHeight - r.top + GAP }
    : { left, top: r.bottom + GAP };
}

/**
 * A small "i" button that opens a plain-language note on what a figure
 * shows and how to read it. Click or tap opens it (hover doesn't exist on
 * touch screens); Escape, a click elsewhere or scrolling closes it. The
 * note renders in a portal so table scroll areas don't clip it.
 */
export function InfoTip({ topic, children }: { topic: GlossaryKey; children?: ReactNode }) {
  const entry: GlossaryEntry = GLOSSARY[topic];
  const [position, setPosition] = useState<Position | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const open = position !== null;

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setPosition(null);
      button.current?.focus();
    };
    const onPointer = (event: PointerEvent) => {
      const target = event.target as Node;
      if (panel.current?.contains(target) || button.current?.contains(target)) return;
      setPosition(null);
    };
    const onMove = (event: Event) => {
      if (event.target instanceof Node && panel.current?.contains(event.target)) return;
      setPosition(null);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("resize", onMove);
      window.removeEventListener("scroll", onMove, true);
    };
  }, [open]);

  const toggle = () => {
    if (open || !button.current) setPosition(null);
    else setPosition(place(button.current));
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className="info"
        aria-label={`What is "${entry.term}"?`}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={toggle}
      >
        <span aria-hidden="true">i</span>
      </button>
      {position &&
        createPortal(
          <div
            ref={panel}
            id={id}
            role="dialog"
            aria-label={entry.term}
            className="info-panel"
            style={{ left: position.left, top: position.top, bottom: position.bottom }}
          >
            <p className="info-term">{entry.term}</p>
            <p>{entry.what}</p>
            {entry.read && (
              <p>
                <strong>How to read it: </strong>
                {entry.read}
              </p>
            )}
            {children}
            {entry.technical && <p className="info-technical">Technical name: {entry.technical}</p>}
          </div>,
          document.body,
        )}
    </>
  );
}

/** A heading with its "i" beside it, kept out of the heading's accessible name. */
export function TitleWithInfo({
  as: Tag = "h2",
  id,
  className = "section-title",
  topic,
  children,
}: {
  as?: "h1" | "h2" | "h3";
  id?: string;
  className?: string;
  topic: GlossaryKey;
  children: ReactNode;
}) {
  return (
    <div className="title-row">
      <Tag id={id} className={className}>
        {children}
      </Tag>
      <InfoTip topic={topic} />
    </div>
  );
}

/**
 * A labeled form control with an "i" next to its label. The button sits
 * outside the <label>, so the control's accessible name stays just the label.
 */
export function Field({
  label,
  topic,
  children,
}: {
  label: string;
  topic?: GlossaryKey;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="field">
      <span className="field-label">
        <label htmlFor={id}>{label}</label>
        {topic && <InfoTip topic={topic} />}
      </span>
      {children(id)}
    </div>
  );
}
