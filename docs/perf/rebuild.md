# Derived data rebuild

Measured with `copilot rebuild` (`backend/src/copilot/pipelines/rebuild.py`), which
drops the feature rows of every instrument in a date range and rebuilds them from
`raw` with no network calls, printing a content digest before and after.

## Setup

- Apple M2, Docker Desktop, Postgres 17 from `docker-compose.yml`
- 52 instruments (the 50-stock report universe in `scripts/report_universe.py`, SPY,
  and one leftover test symbol), daily bars 2012-01-03 to 2025-11-24 from yfinance
- Range rebuilt: sessions 2013-01-02 to 2025-11-24

## Result

```
$ /usr/bin/time -p uv run copilot rebuild --from 2013-01-02 --to 2025-11-24
rebuilt 2013-01-02..2025-11-24: deleted 165520, wrote 165520 rows; digest f8fcda2b3e9a -> f8fcda2b3e9a (identical)
real 32.00
```

Two consecutive runs: 32.0 s and 32.1 s, about 5,200 feature rows per second, with
an identical digest each time. The very first run after adding SPY reported
`CHANGED`, as it should: it created rows that didn't exist before.

The first build of the 50 stocks over the same range (`copilot features build`) wrote
162,250 rows in 22.8 s wall time.

Not yet measured: a full S&P 500 universe (about 10x the rows). TODO(measure) in M8.
