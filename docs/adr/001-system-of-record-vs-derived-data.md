# ADR-001: Raw data as system of record, everything else derived

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 1 "Systems of Record and Derived Data", p. 10; ch. 13 "Combining Specialized Tools by Deriving Data", p. 540

## Context

Prices, news, filings and macro data come from free APIs with tight
budgets (Tiingo 50 requests/hour, FMP 250/day). Features, signals and
backtests change every time the algorithm is improved. If derived values
were mixed with source data, every algorithm change would risk either
re-downloading history or silently mixing old and new logic.

## Decision

- Schema `raw` is the system of record: provider facts are stored once and
  **only inserted**, never updated or deleted. Corrections are new rows.
- Schema `derived` holds features, sentiment, signals and backtests. Every
  derived row carries lineage (`pipeline_version`, `input_snapshot_id`,
  `computed_at`) and the whole schema can be dropped and rebuilt from `raw`
  with no network access (`copilot rebuild`, step 3.07).
- Schemas `ops` (job bookkeeping) and `app` (user state) are separate.
  Created in `migrations/versions/0001_base_schemas.py`.

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| One set of mutable tables | simplest schema | fixes overwrite history; can't tell which logic produced a value | no reproducibility, no audit trail |
| Store only derived data, refetch raw on demand | less storage | every algorithm change costs API budget; providers may revise or drop history | free-tier limits make this impractical |
| Full event sourcing framework | complete audit, projections | new concepts and tooling for one write model | overkill, see ADR-007 |

## Consequences

- Storage grows with revisions, which is acceptable at ~2.6M bars.
- A bug in derived logic is fixed by redeploying and rebuilding, with no
  data repair.
- Code must never write to `raw` except through the ingestion writer.

## Evidence

- Schemas: `backend/migrations/versions/0001_base_schemas.py`, tested in
  `backend/tests/integration/test_migrations.py`
- Rebuild produces identical hashes with networking disabled: `TODO` M3 (step 3.07)

## Revisit when

- Raw storage exceeds what one PostgreSQL node holds comfortably (> 100 GB), or
- another team needs to consume raw data directly (then publish it as a stream).
