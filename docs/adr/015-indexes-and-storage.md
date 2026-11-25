# ADR-015: Point-in-time index now, columnar snapshots for analytics

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 4 "Multicolumn and Secondary Indexes", p. 132; "Column-Oriented Storage", p. 136; ch. 1 "Operational Versus Analytical Systems", p. 3

## Context

Two access patterns: the API and feature builder ask for "latest known
bars for a few symbols as of t" (OLTP-like), while backtests scan
millions of rows across all symbols (analytical).

## Decision

- PostgreSQL index `price_bars_point_in_time` on
  `(instrument_id, bar_date DESC, known_at DESC) INCLUDE (close, adj_close, volume)`
  serves the `DISTINCT ON` point-in-time query.
- Backtests read immutable Parquet feature snapshots through DuckDB/pandas
  instead of the live database (step 3.08).
- No TimescaleDB or partitioning yet: ~2.6M rows (ADR-002).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| TimescaleDB hypertables | compression, time partitioning | extension to operate | not needed below ~100M rows |
| Run backtests on Postgres directly | one store | row-oriented scans, contention with the API | columnar files are faster and immutable |

## Consequences

- Two storage formats to keep consistent. Snapshots are derived and rebuildable.

## Evidence

- Index: `backend/migrations/versions/0003_price_bars.py`
- Query plans on full data: `TODO(measure)`, optional step 1.21 (`docs/perf/`)
- Backtest timing Postgres vs Parquet: `TODO(measure)` M4

## Revisit when

- Intraday data arrives, or the point-in-time query exceeds its p95 budget.
