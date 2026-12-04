import type { NewsFacts, TickerSignal } from "../api/types";
import { pct, price } from "../lib/format";
import { outlookLabel } from "../lib/glossary";
import { TitleWithInfo } from "./InfoTip";
import { methodName } from "./RiskPanel";

/** Example portfolio used to turn percentages into dollars. */
const EXAMPLE_CAPITAL = 10_000;

function swingWord(vol: number): string {
  if (vol < 0.2) return "calmer than most large companies";
  if (vol < 0.35) return "typical for a large company";
  return "jumpier than most large companies";
}

function dollars(share: number): string {
  return `$${Math.round(share * EXAMPLE_CAPITAL).toLocaleString("en-US")}`;
}

/**
 * The key figures as a few plain sentences. Built from the API's numbers
 * with fixed wording, never by the language model, so it can't invent
 * anything: it's the safe first read for someone new to the terms.
 */
export function PlainSummary({ symbol, facts, news }: { symbol: string; facts: TickerSignal; news?: NewsFacts }) {
  const { signal: s, risk: r } = facts;
  const sentences: string[] = [];

  sentences.push(
    `Using the ${methodName(s.model_version).toLowerCase()} method, the system rates ${symbol} as "${outlookLabel(s.direction)}".`,
  );
  if (s.prob !== null && s.prob !== undefined) {
    sentences.push(`It puts the chance of beating the market over the next week at ${pct(s.prob, 0)}.`);
  }
  if (s.direction === "long" && r.weight) {
    sentences.push(
      `It would invest at most ${pct(r.weight)} of your money here: ${dollars(r.weight)} out of every ${dollars(1)}.`,
    );
  } else if (s.direction === "long") {
    sentences.push("It looks strong, but the risk limits leave no room to invest in it right now.");
  } else {
    sentences.push("Because it doesn't look strong, the system wouldn't invest in it right now.");
  }
  if (r.vol_forecast !== null && r.vol_forecast !== undefined) {
    sentences.push(`Its price swings about ${pct(r.vol_forecast, 0)} a year, ${swingWord(r.vol_forecast)}.`);
  }
  if (r.var_1d !== null && r.var_1d !== undefined) {
    const oneIn = r.var_confidence ? Math.round(1 / (1 - r.var_confidence)) : null;
    sentences.push(`On a bad day${oneIn ? ` (about 1 in ${oneIn})` : ""} it could drop ${pct(r.var_1d)} or more.`);
  }
  if (r.stop_price) {
    sentences.push(`The safety exit price is ${price(r.stop_price)}, ${pct(r.stop_distance)} below the price used.`);
  }
  if (news && news.article_count > 0) {
    sentences.push(
      `Recent news: ${news.positive_count} positive, ${news.negative_count} negative and ${news.neutral_count} neutral headlines.`,
    );
  }

  return (
    <section className="summary" aria-labelledby="summary-title">
      <TitleWithInfo id="summary-title" topic="summary">
        In plain words
      </TitleWithInfo>
      <p>{sentences.join(" ")}</p>
      {s.signal_status === "stale" && (
        <p className="summary-warn">This describes an earlier trading day, not today.</p>
      )}
    </section>
  );
}
