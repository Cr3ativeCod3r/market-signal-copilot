import { Link, useParams, useSearchParams } from "react-router-dom";
import { MODELS } from "../api/signals";
import { useBars, useTicker, useTickerNews, useTickerSignal } from "../api/tickers";
import { CandleChart } from "../components/CandleChart";
import { ExplainPanel } from "../components/ExplainPanel";
import { NewsList } from "../components/NewsList";
import { RiskPanel } from "../components/RiskPanel";
import { StalenessBadge } from "../components/StalenessBadge";
import { Loading, ProblemNotice } from "../components/States";

export function TickerPage() {
  const { symbol: raw = "" } = useParams();
  const symbol = raw.toUpperCase();
  const [params] = useSearchParams();
  const model = params.get("model") ?? MODELS[0].id;
  const ticker = useTicker(symbol);
  const bars = useBars(symbol);
  const signal = useTickerSignal(symbol, model);
  const news = useTickerNews(symbol);

  if (ticker.isPending) return <Loading what={symbol} />;
  if (ticker.isError) return <ProblemNotice error={ticker.error} onRetry={() => void ticker.refetch()} />;
  const t = ticker.data;
  const facts = signal.data;

  return (
    <article className="ticker">
      <p className="crumb">
        <Link to="/">Signals</Link>
      </p>
      <header className="ticker-head">
        <h1 className="page-title">
          {t.symbol} <span className="ticker-name">{t.name}</span>
        </h1>
        <p className="muted">
          {[t.sector, t.exchange, t.is_etf ? "ETF" : null].filter(Boolean).join(", ")}
        </p>
      </header>
      <StalenessBadge staleness={t.staleness} dataAsOf={t.data_as_of ?? null} />

      <div className="ticker-grid">
        <section aria-labelledby="chart-title" className="ticker-chart">
          <h2 id="chart-title" className="section-title">
            Price, last 12 months
          </h2>
          {bars.isPending ? (
            <Loading what="prices" />
          ) : bars.isError ? (
            <ProblemNotice error={bars.error} />
          ) : bars.data.bars.length === 0 ? (
            <p className="muted">No bars stored for the last year.</p>
          ) : (
            <CandleChart
              bars={bars.data.bars}
              signalDate={facts?.signal.as_of_date ?? null}
              signalLabel={facts ? `${facts.signal.direction} signal` : undefined}
              stopPrice={facts?.risk.stop_price ?? null}
            />
          )}
        </section>

        <aside aria-labelledby="risk-title" className="ticker-risk">
          <h2 id="risk-title" className="section-title">
            Signal and risk
          </h2>
          {signal.isPending ? (
            <Loading what="the signal" />
          ) : signal.isError ? (
            <ProblemNotice error={signal.error} />
          ) : (
            <RiskPanel facts={signal.data} />
          )}
        </aside>
      </div>

      <section aria-labelledby="explain-title" className="ticker-explain">
        <h2 id="explain-title" className="section-title">
          Explanation
        </h2>
        <p className="muted">
          A local language model writes a short note from the figures on this page. Every number in it is checked
          against our data.
        </p>
        <ExplainPanel
          symbol={t.symbol}
          sources={{ signal: facts?.signal, risk: facts?.risk, news: news.data }}
        />
      </section>

      <section aria-labelledby="news-title" className="ticker-news">
        <h2 id="news-title" className="section-title">
          News, last 14 days
        </h2>
        {news.isPending ? (
          <Loading what="news" />
        ) : news.isError ? (
          <ProblemNotice error={news.error} />
        ) : (
          <NewsList news={news.data} />
        )}
      </section>
    </article>
  );
}
