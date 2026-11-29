import { findSource, segments, type Fact } from "../lib/provenance";

/**
 * Prose with every number marked by provenance: traced to our data (blue,
 * with the source field on hover) or not found in it (red squiggle).
 */
export function SourcedText({ text, known, ungrounded }: { text: string; known: Fact[]; ungrounded: Set<string> }) {
  return (
    <>
      {segments(text).map((s, i) => {
        if (s.kind === "text") return s.text;
        if (ungrounded.has(s.text.trim())) {
          return (
            <mark key={i} className="unsourced" title="No tool returned this number. The model brought it.">
              {s.text}
              <span className="visually-hidden"> (not in our data)</span>
            </mark>
          );
        }
        const source = findSource(s, known);
        return (
          <span key={i} className="sourced" tabIndex={0} title={source ? `${source.path} = ${source.value}` : "From our data"}>
            {s.text}
          </span>
        );
      })}
    </>
  );
}
