import type { NewsFacts } from "../api/types";
import { day, num } from "../lib/format";

/** Headlines we knew about by now, with FinBERT's sentiment for each. */
export function NewsList({ news }: { news: NewsFacts }) {
  if (news.article_count === 0) {
    return (
      <p className="muted">
        No scored news since {day(news.since)}. News is fetched with the nightly run and scored by FinBERT.
      </p>
    );
  }
  return (
    <>
      <p className="muted">
        {news.article_count} articles since {day(news.since)}: {news.positive_count} positive,{" "}
        {news.negative_count} negative, {news.neutral_count} neutral. Mean sentiment{" "}
        {num(news.mean_sentiment)}.
      </p>
      <ul className="news">
        {news.headlines.map((h) => (
          <li key={`${h.published_at}-${h.title}`}>
            <span className={`sentiment sentiment-${h.label}`} title={`FinBERT score ${num(h.sentiment)}`}>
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
