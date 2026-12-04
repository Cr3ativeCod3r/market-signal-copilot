import { Link, useParams, useSearchParams } from "react-router-dom";
import { MODELS } from "../api/signals";
import { useBars, useTicker, useTickerNews, useTickerSignal } from "../api/tickers";
import { CandleChart } from "../components/CandleChart";
import { ExplainPanel } from "../components/ExplainPanel";
import { TitleWithInfo } from "../components/InfoTip";
import { NewsList } from "../components/NewsList";
import { PlainSummary } from "../components/PlainSummary";
import { RiskPanel } from "../components/RiskPanel";
import { StalenessBadge } from "../components/StalenessBadge";
import { Loading, ProblemNotice } from "../components/States";
import { outlookLabel } from "../lib/glossary";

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
        <Link to="/">← Back to today's signals</Link>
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
      {facts && <PlainSummary symbol={t.symbol} facts={facts} news={news.data} />}

      <div className="ticker-grid">
        <section aria-labelledby="chart-title" className="ticker-chart">
          <TitleWithInfo id="chart-title" topic="chart">
            Price over the last 12 months
          </TitleWithInfo>
          <p className="legend" aria-hidden="true">
            <span className="legend-up">■ day closed higher</span>
            <span className="legend-down">■ day closed lower</span>
            <span className="legend-signal">▼ signal day</span>
            <span className="legend-stop">- - safety exit price</span>
          </p>
          {bars.isPending ? (
            <Loading what="prices" />
          ) : bars.isError ? (
            <ProblemNotice error={bars.error} />
          ) : bars.data.bars.length === 0 ? (
            <p className="muted">No prices stored for the last year yet.</p>
          ) : (
            <CandleChart
              bars={bars.data.bars}
              signalDate={facts?.signal.as_of_date ?? null}
              signalLabel={facts ? outlookLabel(facts.signal.direction) : undefined}
              stopPrice={facts?.risk.stop_price ?? null}
            />
          )}
        </section>

        <aside aria-labelledby="risk-title" className="ticker-risk">
          <TitleWithInfo id="risk-title" topic="riskPanel">
            Signal and risk
          </TitleWithInfo>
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
        <TitleWithInfo id="explain-title" topic="explain">
          Explain it to me
        </TitleWithInfo>
        <p className="muted">
          Press the button and an AI running on this computer writes a short note in plain words from the figures on
          this page. Every number in the note is checked against our data.
        </p>
        <ExplainPanel
          symbol={t.symbol}
          sources={{ signal: facts?.signal, risk: facts?.risk, news: news.data }}
        />
      </section>

      <section aria-labelledby="news-title" className="ticker-news">
        <TitleWithInfo id="news-title" topic="news">
          News from the last 14 days
        </TitleWithInfo>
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
