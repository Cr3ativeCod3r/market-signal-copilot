# ADR-016: Strict integrity, explicit timeliness, audited data

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 13 "Timeliness and Integrity", p. 571; "Trust, but Verify", p. 574–579

## Context

Free data arrives late and is sometimes wrong (impossible ranges,
holidays with prices, duplicates). Users should see stale data marked as
stale, but wrong data must never enter the system of record unnoticed.

## Decision

- **Integrity, enforced twice:** pandera validation with readable reasons
  (`backend/src/copilot/ingestion/validation.py`) and CHECK constraints in
  the database (`prices_positive`, `high_low_range`, `volume_non_negative`,
  `symbol_is_upper`).
- **Quarantine:** rejected records go to `raw.quarantine` with the reason
  and payload id, in the same transaction as the accepted ones.
- **Timeliness, explicit:** API responses will carry `data_as_of` and
  `staleness` (step 6.01). The UI shows a badge (step 7.04).
- **Audit:** nightly cross-provider reconciliation (step 6.13).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Drop invalid rows silently | simple | problems invisible | can't audit what was rejected |
| Fail the whole batch on one bad row | strict | one bad Yahoo row blocks 500 symbols | availability matters too |

## Consequences

- Quarantine needs occasional review (data quality screen in M7).

## Evidence

- `backend/tests/unit/test_bar_validation.py`
- `backend/tests/integration/test_price_bars_schema.py` (DB constraints)
- `backend/tests/integration/test_bar_writer.py::test_invalid_bars_go_to_quarantine`

## Revisit when

- Quarantine volume exceeds ~1% of daily rows (then add per-provider quality scoring).
