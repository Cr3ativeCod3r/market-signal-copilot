# ADR-006: Bitemporal raw data and point-in-time reads

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 12 "Reasoning About Time", p. 518–523 ("Event time versus processing time", straggler events)

## Context

The most expensive bug in a backtest is **look-ahead bias**: computing a
signal for day T with information that only became available later.
Sources of it here: news fetched days after publication, prices revised
for splits or errors, macro data revised months later, and today's S&P
500 list applied to the past (survivorship bias).

## Decision

- Every raw fact has two times: `event_time` (e.g. `bar_date`) and
  `known_at`, assigned by the database in the writing transaction (one
  clock). Schema: `backend/migrations/versions/0003_price_bars.py`.
- Revisions are new rows with a later `known_at` (see ADR-007).
- Reads of raw prices go through one function, `PriceReader.bars_as_of(t)`
  (`repositories/prices.py`): facts with `known_at <= t` and
  `event_time <= t`, newest version first, Tiingo preferred over yfinance.
- `domain/point_in_time.py::select_as_of` is the executable specification.
  The SQL reader is tested against it.
- Universe membership is point-in-time too: former S&P 500 members are kept
  with their removal date (`Instrument.in_sp500_on`).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Overwrite bars with the latest values | simplest | a backtest silently uses revised data it couldn't have had | the bug we exist to prevent |
| Only store `ingested_at`, no history of versions | less storage | revisions lost | can't reproduce what was known at t |
| Snapshot whole tables daily | trivial queries | ~2.6M rows × N days | storage grows without bound |

## Consequences

- Every query must pick an `as_of`. Forgetting is prevented by funnelling
  feature code through the reader (architecture test in step 3.05).
- Membership data is unofficial (Wikipedia + a community dataset): it can
  lag, former members have no name/CIK, and renames look like remove + add.

## Evidence

- `backend/tests/unit/test_point_in_time.py`: hypothesis property: appending
  facts learned after t never changes the answer for t (300 examples)
- `backend/tests/integration/test_price_reader.py`: SQL reader == specification on a random 200-fact history at 25 instants
- `backend/tests/integration/test_bar_writer.py`: revision appended, not updated

## Revisit when

- Intraday data is added (then known_at granularity and late-arrival
  windows need a watermark design).
