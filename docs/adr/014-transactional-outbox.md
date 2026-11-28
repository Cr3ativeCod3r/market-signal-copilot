# ADR-014: Transactional outbox, tailed like a log

- Status: accepted
- Date: 2026-11-28
- DDIA reference: ch. 12 "Keeping Systems in Sync" (dual writes), p. 500–506;
  ch. 5 "Durable Execution and Workflows", p. 189

## Context

The daily job publishes a new set of signals by refreshing the materialized
view `derived.signal_dashboard`. The UI (M7) should refresh itself when that
happens instead of polling every screen. The obvious way is a dual write:
commit the data, then send a message to the browser (or to Redis pub/sub). A
crash, deploy or network error between the two steps loses the message, and
the reverse order announces data that may never commit. Neither failure is
visible: the UI simply stays stale.

There is one producer (the worker) and one kind of consumer (browsers over
SSE), on a single node ([ADR-002](002-single-node-modular-monolith.md)).

## Decision

- **The event is a row written in the same transaction as the change.** The
  dashboard step of `DailyDerived` (`services/derived.py`) refreshes the view
  and inserts `signals_updated {as_of_date}` into `app.outbox` (migration
  0021) inside one transaction. The event exists if and only if the new data
  committed.
- **No relay process, no "sent" flag.** `GET /v1/events`
  (`api/v1/events.py`, `services/events.py`) streams the outbox over SSE. Each
  connection tails the table by id, like a consumer of a log keeping its own
  offset: the SSE `id` is the outbox id, and the browser sends it back as
  `Last-Event-ID` when it reconnects.
- **At-least-once delivery.** After a reconnect a client can see an event
  again, so handlers must be idempotent. The intended handler,
  `queryClient.invalidateQueries`, is. A new client starts at the end of the
  log: it wants news, not history.
- Streams send keep-alive comments while idle and end after
  `events_max_stream_seconds` (default 300); clients reconnect and resume.
  Polling interval: `events_poll_seconds` (default 2).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Dual write: commit, then publish to Redis pub/sub | Simple, instant | Lost or phantom messages on a crash between steps; pub/sub drops messages for disconnected clients | The failure mode this ADR exists to remove |
| Outbox + relay that publishes and marks rows sent | Classic pattern, consumers need no DB access | Extra process; "sent" only means "handed to pub/sub", which still drops messages for offline browsers; needs its own leases | Moves the dual write instead of removing it |
| Postgres `LISTEN/NOTIFY` | Push, no polling | Notifications are lost while no listener is connected; payload limit; one connection per API process held open | Fine as a wake-up hint later, not as the record |
| Kafka / Debezium CDC | Replayable log, many consumers | A broker and connector to run for one producer and one event type | Not justified at this scale (README, "deliberately does not do") |

## Consequences

- No lost notifications: whatever committed is delivered to every client
  that reconnects with its last id. Clients must tolerate duplicates.
- Each open SSE connection polls the outbox every 2 s. That is one indexed
  query (primary key range) per connection; fine for a portfolio-scale API
  (< 10 requests/s, `docs/nfr.md`).
- The outbox grows by about one row per session. There is no pruning yet;
  at ~252 rows a year it doesn't need one.

## Evidence

- `tests/integration/test_outbox_events.py`: an event commits with the change
  or not at all (rollback test); after a "crash after commit" with no relay,
  a client resuming from its last id gets the missed event, and gets it again
  on a second resume (at-least-once); `/v1/events` resumes after
  `Last-Event-ID` and does not replay history to new clients.
- `tests/integration/test_signal_pipeline.py::test_daily_job_runs_once_per_session`:
  the daily job writes exactly one `signals_updated` event per session.

## Revisit when

- More than one consumer type needs the events (e.g. email alerts, a second
  service), or the poll load matters (> 200 concurrent SSE connections): add a
  `LISTEN/NOTIFY` wake-up or a relay to a real log.
- The outbox passes 1M rows: add time-based pruning.
