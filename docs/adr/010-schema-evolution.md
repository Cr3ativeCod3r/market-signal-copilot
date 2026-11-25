# ADR-010: Schema evolution and compatibility

- Status: accepted
- Date: 2026-11-25
- DDIA reference: ch. 5 "Encoding and Evolution", p. 161–178 ("data outlives code"), "Dataflow Through Services: REST and RPC", p. 180

## Context

Stored data outlives the code that wrote it. Provider response formats
change without notice, our parsers will have bugs, and during a deploy
old and new code run side by side. The React client and the API also
evolve independently.

## Decision

- **Keep raw provider payloads** (`raw.provider_payloads`, JSONB +
  `parser_version`) so history can be re-parsed after a parser fix
  without re-fetching (step 1.20).
- **API compatibility:** all routes under `/v1`. Only additive changes
  (new optional fields). Removing or retyping a field requires `/v2`.
  Provider input models ignore unknown fields.
- **Migrations:** hand-written Alembic migrations in expand → migrate →
  contract order. Every migration has a working `downgrade`, and an
  integration test runs both directions.
- **Frontend contract:** TypeScript types generated from OpenAPI. CI fails
  on breaking changes (`oasdiff`, step 7.02).

## Alternatives considered

| Option | Pros | Cons | Why not |
|---|---|---|---|
| Parse and discard raw payloads | less storage | a parser bug means re-fetching history against rate limits | data outlives code |
| Alembic autogenerate | faster to write | misses partial indexes, CHECKs, defaults like `known_at DEFAULT now()` | the schema relies on exactly those |
| Unversioned API, frontend in lockstep | less ceremony | any change can break a cached client | cheap insurance with `/v1` + contract check |

## Consequences

- JSONB payload storage grows with every fetch, which is fine at this scale.
- Breaking API changes are visible and deliberate.

## Evidence

- Migration round-trip test: `backend/tests/integration/test_migrations.py`
- Re-parse test: `TODO` M1 (step 1.20)
- Contract check in CI: `TODO` M7 (step 7.02)

## Revisit when

- Payload storage exceeds 20% of the database size, or
- a second API consumer appears (then publish a formal deprecation policy).
