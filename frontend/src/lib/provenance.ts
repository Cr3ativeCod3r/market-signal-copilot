/**
 * Where does each number in an explanation come from?
 *
 * Mirrors the server's grounding check (copilot/domain/grounding.py): a number
 * counts as found when it equals a value as written, rounded to the decimals
 * shown, as a percentage of a fraction, or without its sign. The server's
 * verdict decides what is ungrounded; this only finds the field to name in
 * the tooltip, from the facts the page already shows.
 */

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "number"; text: string; value: number; decimals: number; isDate: boolean };

const TOKEN =
  /(\d{4}-\d{2}-\d{2})|(?<![\w.])[-+−]?\$?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(\s?%)?(?!\w)/g;

export function segments(text: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    const index = m.index ?? 0;
    if (index > last) out.push({ kind: "text", text: text.slice(last, index) });
    const raw = m[0];
    if (m[1]) {
      out.push({ kind: "number", text: raw, value: Number.NaN, decimals: 0, isDate: true });
    } else {
      const digits = (m[2] ?? "").replace(/,/g, "");
      const negative = raw.startsWith("-") || raw.startsWith("−");
      const value = Number(digits) * (negative ? -1 : 1);
      const decimals = digits.includes(".") ? (digits.split(".")[1]?.length ?? 0) : 0;
      out.push({ kind: "number", text: raw, value, decimals, isDate: false });
    }
    last = index + raw.length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

export interface Fact {
  path: string;
  value: number | string;
}

/** Flatten tool outputs into (path, value) pairs for numbers and ISO dates. */
export function facts(sources: Record<string, unknown>): Fact[] {
  const out: Fact[] = [];
  const walk = (value: unknown, path: string) => {
    if (typeof value === "number" && Number.isFinite(value)) out.push({ path, value });
    else if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}/.test(value)) out.push({ path, value: value.slice(0, 10) });
    else if (Array.isArray(value)) value.forEach((v, i) => walk(v, `${path}[${i}]`));
    else if (value && typeof value === "object") {
      for (const [k, v] of Object.entries(value)) walk(v, path ? `${path}.${k}` : k);
    }
  };
  walk(sources, "");
  return out;
}

export function findSource(segment: Segment, known: Fact[]): Fact | null {
  if (segment.kind !== "number") return null;
  if (segment.isDate) return known.find((f) => f.value === segment.text) ?? null;
  const tolerance = 0.5 * 10 ** -segment.decimals + 1e-9;
  return (
    known.find(
      (f) =>
        typeof f.value === "number" &&
        [f.value, f.value * 100].some((c) => Math.abs(Math.abs(c) - Math.abs(segment.value)) <= tolerance),
    ) ?? null
  );
}
