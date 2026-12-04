/**
 * Plain-language help for every figure and control in the app, written for
 * someone who has never traded. Each entry answers two questions: what does
 * this show, and how do I read it. The technical name comes last, so the
 * README, ADRs and API stay searchable from the screen.
 *
 * Thresholds quoted here mirror the backend defaults (signal pipeline,
 * baseline model, risk settings). Keep them in step when those change.
 */

export interface GlossaryEntry {
  /** The name shown on screen. */
  term: string;
  /** What the figure or control is, in one or two sentences. */
  what: string;
  /** How to read it: which values are good, bad or normal. */
  read?: string;
  /** The technical name, for readers who want to look it up. */
  technical?: string;
}

export const GLOSSARY = {
  // Signals list
  signalsPage: {
    term: "Today's signals",
    what:
      "A list of the 500 largest US companies (the S&P 500). For each one the system has worked out an outlook, a suggested size and how risky it is, after the last market close.",
    read:
      "Start with the Outlook column, then check how much the system would put in (Suggested size) and how much it could lose on a bad day. Click a stock's symbol for its chart, news and a plain-words explanation.",
  },
  model: {
    term: "Method",
    what: "Which of the two methods produced the signals on this page.",
    read:
      "Simple rule: favors stocks that rose over the past year and have good news. Easy to follow, and the yardstick the other method has to beat. Machine learning: a model that learned from past data how often stocks like this one did better than the market. Try both; when they agree, the signal is more convincing.",
    technical: "baseline@1 (12-1 momentum + sentiment) or lgbm@1 (calibrated LightGBM)",
  },
  directionFilter: {
    term: "Show",
    what: "Filters the list by outlook.",
    read: "Pick \"Looks strong\" to see only the stocks the system rates above the market.",
  },
  outlook: {
    term: "Outlook",
    what: "The system's overall view of the stock compared with the rest of the US market.",
    read:
      "Looks strong: expected to do better than the market. No clear view: nothing stands out. Looks weak: expected to do worse. It is a statistical estimate and is often wrong; it is not a recommendation to buy or sell.",
    technical: "Signal direction: long / neutral / avoid",
  },
  strength: {
    term: "Strength",
    what: "How strongly the method holds its view, as one number.",
    read:
      "Simple rule: roughly -3 to +3, where 0 is an average stock. Above +0.5 counts as \"looks strong\" (only if the price is also in an uptrend), below -0.5 as \"looks weak\". Machine learning: the same number as the chance next to it, from 0 to 1.",
    technical: "Signal score",
  },
  chance: {
    term: "Chance to beat the market",
    what:
      "The machine-learning model's estimate of how likely this stock is to do better than the S&P 500 as a whole over the next 5 trading days (about one week).",
    read:
      "50% is a coin flip. 55% or more gives \"looks strong\", 45% or less gives \"looks weak\". Small edges are normal: even 55% means the stock lags the market almost half the time. The simple rule doesn't estimate chances, so this shows n/a for it.",
    technical: "Calibrated probability of beating SPY over 5 sessions",
  },
  size: {
    term: "Suggested size",
    what: "The largest share of your total money the system would put into this stock.",
    read:
      "3% means $300 out of every $10,000. Calm stocks get a bigger share and jumpy ones a smaller one, so each holding carries a similar amount of risk. There are limits per stock, per industry and in total. Only stocks that look strong get a size; the rest show 0%.",
    technical: "Position weight after volatility targeting and position, sector and gross caps",
  },
  swings: {
    term: "Expected swings",
    what: "How much the price is expected to move up and down over a year.",
    read:
      "Around 20% is typical for a large US company; 40% or more means big, frequent moves. Bigger swings mean more risk, so the suggested size gets smaller.",
    technical: "Annualized volatility forecast for the next 21 sessions",
  },
  badDay: {
    term: "Bad-day loss",
    what: "How much this stock could realistically drop in a single bad day.",
    read:
      "3% means that on 19 trading days out of 20 the drop should be smaller than 3%. On the remaining day in 20 it can be bigger, sometimes much bigger.",
    technical: "1-day Value at Risk (VaR), usually at 95% confidence",
  },
  worstDays: {
    term: "Worst-day loss",
    what: "The average drop on those rare really bad days: the ones worse than the bad-day loss.",
    read: "Always at least as big as the bad-day loss. A big gap between the two means the bad days can be very bad.",
    technical: "1-day Conditional VaR (expected shortfall)",
  },
  stop: {
    term: "Safety exit price",
    what: "A price below today's level. If the stock falls to it, the plan is to sell and stop the loss growing.",
    read:
      "It is set a few normal daily moves below the price, so ordinary ups and downs don't trigger it. On the chart it is the dashed red line. Prices can jump past it overnight, so the real loss can be larger.",
    technical: "Stop-loss at a multiple of the Average True Range (ATR)",
  },
  lossAtStop: {
    term: "Loss if the exit is hit",
    what: "How much of your whole portfolio you would lose if the stock fell to the safety exit price and you sold.",
    read:
      "Kept small on purpose: it is the suggested size times the distance to the exit. 0.5% means $50 out of every $10,000 you have.",
    technical: "Portfolio drawdown at the stop",
  },
  lastPrice: {
    term: "Last price",
    what: "The price at the close of the last trading day we have data for, in US dollars.",
    technical: "Split- and dividend-adjusted close",
  },
  industry: {
    term: "Industry",
    what: "The part of the economy the company belongs to, such as Information Technology or Health Care.",
    read: "The system limits how much money goes into a single industry, so one bad sector can't sink everything.",
    technical: "GICS sector",
  },
  partialInputs: {
    term: "Partial data",
    what:
      "Some of the data this signal needs (prices, news or economic figures) was missing when it was computed.",
    read: "The signal still exists but rests on less information. Treat it with extra caution.",
    technical: "incomplete = true",
  },
  freshness: {
    term: "How fresh the data is",
    what:
      "US stock markets trade on weekdays and close at 4 pm New York time. The system updates after each close. This line says which trading day the numbers belong to.",
    read:
      "Up to date: includes the latest trading day. One day behind: today's update hasn't run yet. Old data: the numbers describe an earlier day, not today; the person running the app needs to refresh the data.",
    technical: "Staleness in NYSE sessions",
  },

  // Ticker page
  summary: {
    term: "In plain words",
    what: "The key numbers for this stock turned into a few sentences, computed directly from our data (no AI involved).",
  },
  chart: {
    term: "Price chart",
    what:
      "One candle per trading day over the last year. A green candle means the price closed higher than it opened that day; a red one means it closed lower. The thin lines above and below show the day's highest and lowest price.",
    read:
      "The arrow marks the day the signal was worked out. The dashed red line is the safety exit price. Scroll to zoom and drag to move along the timeline; hover a candle to see its prices.",
    technical: "Daily OHLC candlesticks, adjusted",
  },
  riskPanel: {
    term: "Signal and risk",
    what:
      "Every number behind this stock's signal, each with one sentence on what it means. The AI explanation below reads exactly these numbers.",
  },
  news: {
    term: "News mood",
    what:
      "Recent headlines about the company. Each one was read by an AI model trained on financial news and labeled positive, negative or neutral.",
    read:
      "The average mood runs from -1 (all bad news) to +1 (all good news); near 0 means mixed or neutral. News mood is only one input to the signal, and headlines can be misread.",
    technical: "FinBERT sentiment, last 14 days",
  },
  explain: {
    term: "AI explanation",
    what:
      "A small AI model running on this computer (free, nothing is sent to an outside AI service) reads the numbers on this page and writes a short note: why the signal is what it is, the risks, and what would prove it wrong.",
    read:
      "The AI never calculates numbers itself. Numbers underlined in blue came from our data: hover one to see where from. Numbers with a red wavy line were not found in our data, so don't rely on them. Writing takes a few seconds.",
    technical: "Local LLM (Ollama) with tool calls and a grounding check",
  },
  question: {
    term: "Your question",
    what: "Optional. Ask something specific, in English, such as \"Is the news good or bad?\" or \"What is the biggest risk?\".",
    read: "Leave it empty for a general explanation.",
  },

  // Backtests
  backtestsPage: {
    term: "Strategy tests",
    what:
      "Replays a strategy over past years as if you had followed it, including trading costs, and compares the result with simply buying the whole market (SPY) and holding it.",
    read:
      "Only the test period counts: years the model never saw while learning. A strategy that did worse than the market is shown as worse. Past results don't promise future ones.",
    technical: "Walk-forward backtest, out of sample, after costs",
  },
  snapshot: {
    term: "Data snapshot",
    what:
      "A frozen copy of the historical data the test runs on, named by a 16-character code (digits and letters a to f). The same snapshot always gives the same result, so tests can be repeated and compared.",
    read:
      "Whoever runs the app creates one with \"copilot snapshot export\", which prints the code. Paste it here.",
    technical: "Content-addressed Parquet snapshot id",
  },
  strategy: {
    term: "Strategy",
    what: "Which method picks the stocks during the test.",
    read: "The same two methods as on the signals page: the simple rule, or machine learning.",
  },
  topN: {
    term: "Stocks held",
    what: "How many of the best-rated stocks the strategy holds at any time.",
    read: "Fewer stocks means more concentrated bets and bigger swings; more stocks spreads the risk.",
    technical: "top_n",
  },
  compare: {
    term: "Compare two tests",
    what: "Shows the difference between this test and another one: the other's figures minus this one's.",
    read: "Compare only tests on the same data snapshot; otherwise the difference is not like for like.",
  },
  cagr: {
    term: "Yearly return",
    what: "The average gain per year, as if gains were reinvested.",
    read: "10% means $10,000 grew to about $11,000 in a typical year. Compare it with the market column.",
    technical: "CAGR (compound annual growth rate)",
  },
  totalReturn: {
    term: "Total return",
    what: "The gain or loss over the whole test period.",
    read: "50% means $10,000 became $15,000 by the end.",
  },
  volatility: {
    term: "Swings",
    what: "How much the value moved up and down, per year.",
    read: "Lower is calmer. Compare with the market: a strategy that swings more should also earn more.",
    technical: "Annualized volatility",
  },
  sharpe: {
    term: "Return per unit of risk",
    what: "How much return the strategy earned for each unit of swings it went through.",
    read: "Higher is better. Below 0.5 is weak, around 1 is good, above 1.5 is unusual and worth double-checking.",
    technical: "Sharpe ratio",
  },
  drawdown: {
    term: "Worst fall",
    what: "The biggest drop from a high point to a later low point during the test.",
    read: "-30% means at the worst moment $10,000 had become $7,000. Ask yourself whether you would have held on.",
    technical: "Maximum drawdown",
  },
  turnover: {
    term: "Daily trading",
    what: "On average, how much of the portfolio was bought or sold each day.",
    read: "More trading means higher costs. Those costs are already taken out of the results.",
    technical: "Average daily turnover",
  },

  // Watchlists
  watchlistsPage: {
    term: "Watchlists",
    what: "Your own lists of stocks to keep an eye on, for example \"Tech\" or \"Dividend stocks\".",
    read:
      "Click a list to edit it, or a symbol to open that stock. If the same list was changed in another window, the app asks which version to keep instead of losing either.",
  },
  symbols: {
    term: "Symbols",
    what: "The short codes stocks trade under, such as AAPL for Apple or MSFT for Microsoft.",
    read: "Separate them with commas or spaces. Only US-listed stocks are supported.",
    technical: "Ticker symbols",
  },

  // Data quality
  dataQualityPage: {
    term: "Data checks",
    what:
      "The app uses free data, which is sometimes late or wrong. Every night it checks the stored prices for gaps, odd jumps and disagreements between two data providers.",
    read:
      "No issues means the prices look consistent. Issues are listed rather than fixed silently, so you know which stocks to treat with caution.",
    technical: "Nightly data quality audit",
  },
} satisfies Record<string, GlossaryEntry>;

export type GlossaryKey = keyof typeof GLOSSARY;

/** Plain-language names for the signal directions the API returns. */
export const OUTLOOK: Record<string, { label: string; mark: string }> = {
  long: { label: "Looks strong", mark: "▲" },
  neutral: { label: "No clear view", mark: "●" },
  avoid: { label: "Looks weak", mark: "▼" },
};

export function outlookLabel(direction: string): string {
  return OUTLOOK[direction]?.label ?? direction;
}
