import type { NewsFacts } from "../api/types";
import { day, num } from "../lib/format";

function mood(mean: number | null | undefined): string {
  if (mean === null || mean === undefined) return "";
  if (mean > 0.15) return " (mostly good news)";
  if (mean < -0.15) return " (mostly bad news)";
  return " (mixed or neutral)";
}


/** Headlines we knew about by now, with FinBERT's sentiment for each. */
export function NewsList({ news }: { news: NewsFacts }) {
  if (news.article_count === 0) {
    return (
      <p className="muted">
        No scored news since {day(news.since)}. News is collected and rated every night, so check back after the next
        update.
      </p>
    );
  }
  return (
    <>
      <p className="muted">
        {news.article_count} articles since {day(news.since)}: {news.positive_count} positive,{" "}
        {news.negative_count} negative, {news.neutral_count} neutral. Average mood{" "}
        {num(news.mean_sentiment)} on a scale from -1 to +1{mood(news.mean_sentiment)}.
      </p>
      <ul className="news">
        {news.headlines.map((h) => (
          <li key={`${h.published_at}-${h.title}`}>
            <span className={`sentiment sentiment-${h.label}`} title={`Mood score ${num(h.sentiment)} (from -1 to +1)`}>
              {h.label}
            </span>
            <span className="news-title">{h.title}</span>
            <span className="news-meta">
              {h.publisher ? `${h.publisher}, ` : ""}
              {day(h.published_at)}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
