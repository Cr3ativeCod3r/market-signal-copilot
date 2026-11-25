# ADR-009: Backtests as deterministic batch jobs over immutable snapshots

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 11 "Batch Processing", p. 451–452 (immutable inputs, outputs rebuilt from scratch, human fault tolerance); ch. 4 column-oriented storage, p. 136–143

## Context

A backtest result is only worth something if it can be reproduced: by
me after a code change, by a reviewer, or in an interview. Three things
make that hard here:

- The feature store changes underneath: corrections append new versions
  (ADR-019), and the daily job adds a session every evening.
- Model training has hidden nondeterminism: thread scheduling in
  LightGBM, row order, unseeded randomness.
- Results get overwritten: rerunning "the backtest" after a fix destroys
  the evidence of what the old code produced.

The data is small enough to copy: the report snapshot is 162,250 feature
rows and 165,515 prices, about 14 MB of Parquet.

## Decision

- **Immutable input.** A backtest reads a Parquet snapshot
  (`snapshots/store.py`), never the live database. Its id is a hash of the
  canonical content (column order, row order, dtypes), and loading
  re-hashes it, so an edited snapshot is refused. Snapshots are read with
  DuckDB (columnar, no server).
- **Pure function.** `backtest/run.py::run_backtest(snapshot, config, seed)`
  touches no database, network or clock. LightGBM runs single-threaded in
  deterministic mode with a fixed seed, and training rows are sorted first.
- **Content-addressed results.** `cache_key = sha256(snapshot_id, config,
  CODE_VERSION, seed)` is `UNIQUE` in `derived.backtest_runs`. The same key
  is computed once and then served from the table
  (`services/backtests.py`). Changing the code bumps `CODE_VERSION`, which
  gives new keys, so old results stay next to new ones and are never overwritten.
- **Reports are generated, not written.** `scripts/backtest_report.py`
  produces `docs/results/backtest.md` from a snapshot id. Timings go to
  stdout, so the file itself is reproducible byte for byte.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Backtest straight from Postgres | no export step, always fresh | the input changes between runs; results can't be pinned to data | reproducibility is the requirement |
| Snapshot = `pg_dump` or a table copy | one tool | heavy, no content id, row order not canonical | Parquet + a content hash is smaller and verifiable |
| Experiment tracker (MLflow) | UI, artifact store | a new service to run (ADR-002) | a table keyed by a hash covers one user's needs |
| Multithreaded LightGBM | faster training | results vary in the last bits between runs | ~35 s per run is acceptable |

## Consequences

- A result is evidence: anyone with the snapshot can recompute it exactly,
  and a bug fix shows up as a new run next to the old one, not instead of it.
- Snapshots must be kept (they are gitignored data, not code). A fresh
  provider download can yield a different snapshot id, because adjusted history
  gets revised. That is the honest outcome: different data, different id.
- Single-threaded training costs speed: the report backtest takes about
  35 s for LightGBM on an Apple M2.
- `CODE_VERSION` is bumped by hand. Forgetting to bump it would serve a stale
  cached result for changed code. Mitigation: bump it in any commit that
  touches `backtest/`, `ml/` or `signals/`. Revisit if this is ever missed.

## Evidence

- `backend/tests/unit/test_backtest_run.py`: two runs give byte-identical
  metrics JSON and predictions, and the cache key changes with every input
- `backend/tests/unit/test_lightgbm_model.py`: a shuffled copy of the data
  trains an identical model
- `backend/tests/unit/test_snapshot_store.py`: same content gives the same
  id, any edit gives a new one, and a tampered file is refused
- `backend/tests/integration/test_backtest_service.py`: the second call is
  served from `derived.backtest_runs` without recomputing
- `docs/results/backtest.md`: generated twice from snapshot
  `eaf9b5dcd62528a3` with identical MD5

## Revisit when

- A backtest takes more than about 10 minutes (e.g. the full S&P 500 with
  hyperparameter sweeps): parallelize across folds or seeds, not inside
  one fit, so each fit stays deterministic.
- More than one person runs experiments and needs to compare them: then an
  experiment tracker earns its operational cost.
