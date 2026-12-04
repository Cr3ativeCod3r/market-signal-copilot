# ADR-013: Optimistic concurrency for user edits (ETag + If-Match)

- Status: accepted
- Date: 2026-11-29
- DDIA reference: ch. 8 "Preventing Lost Updates" (compare-and-set,
  conflict detection), p. 299–303

## Context

Watchlists are the first state users edit. The same list can be open in two
tabs, or on a laptop and a phone. Each client reads the list, edits it locally
and saves the whole list back (a read-modify-write cycle). Without a check,
the second save silently replaces the first: a lost update. Nobody is told,
and the lost edit can't be recovered.

Edits are rare and conflicts rarer (one user, a handful of lists), so locking
a list while someone looks at it would cost more than the conflicts it
prevents.

## Decision

- **Version per row, exposed as an ETag.** `app.watchlists.version`
  (migration 0020) starts at 1 and goes up on every write. `GET` returns it
  as `ETag: "N"` (`api/v1/watchlists.py`).
- **Compare-and-set on write.** `PUT` and `DELETE` must send `If-Match` with
  the ETag they read; the update runs as one
  `UPDATE ... WHERE id = :id AND version = :expected`. Zero rows means someone
  wrote in between: **412 Precondition Failed**. No `If-Match` at all is
  **428 Precondition Required**, so a client can't skip the check.
- **The user resolves the conflict, not the server.** On 412 the web app
  (`frontend/src/pages/WatchlistsPage.tsx`) refetches, shows the other
  version next to the user's draft, and offers "Keep their version" or
  "Overwrite with mine". Overwriting retries with the ETag just seen, so it
  is a deliberate overwrite of a version the user has looked at.
- Creation is idempotent by `Idempotency-Key` like every mutating endpoint
  ([ADR-008](008-idempotent-writes.md)).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Last write wins | Nothing to build | Silent lost updates | The failure this ADR prevents |
| Pessimistic lock (`SELECT ... FOR UPDATE` held, or an "editing" flag) | No conflicts at all | A lock held across a user's think time; abandoned tabs keep lists locked; needs expiry | Costs more than the rare conflicts |
| Server-side merge (set union of symbols, field-level merge) | Fewer dialogs | Guesses intent: a removed symbol comes back from the other version | Wrong merges are worse than a question |
| CRDTs | Automatic convergence | Heavy machinery for a list one person edits | Not justified (DDIA ch. 6 territory) |

## Consequences

- No edit is lost without the user deciding. The cost is a dialog in the rare
  case of concurrent edits, and clients must keep the ETag they read.
- Server state stays in TanStack Query: the ETag travels with the cached
  response, so the editor always saves against the version it shows.
- `DELETE` is checked too: a list changed elsewhere can't be deleted by a tab
  that never saw the change.

## Evidence

- `backend/tests/integration/test_api_watchlists.py::test_a_stale_etag_cannot_overwrite_a_newer_change`:
  two saves from the same read race; one wins, the other gets 412, and the
  stored list is the winner's, never a merge.
- `test_if_match_is_required_and_delete_checks_it`: 428 without `If-Match`,
  412 on a stale delete.
- `frontend/src/pages/WatchlistsPage.test.tsx` and
  `frontend/e2e/watchlist.spec.ts`: 412 opens the conflict dialog with both
  versions; overwriting sends `If-Match` with the new version (`"1"` then
  `"2"`).

## Revisit when

- Lists become shared between users, or conflicts show up in logs more than
  once a week: consider per-field updates (PATCH with JSON Patch) so edits to
  different fields don't conflict.
