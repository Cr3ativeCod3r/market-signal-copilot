"""App: backtest requests, made idempotent by the client's key.

A request is user-facing state, not derived data: it records who asked
for what and where the answer is. The UNIQUE idempotency key is what
turns a double click or a client retry into one run (DDIA ch. 13, the
end-to-end argument): the client generates the key when the form opens,
and the database, not application code, decides that a second insert
with the same key is the same request.

The table doubles as the work queue for the worker (claimed with
FOR UPDATE SKIP LOCKED), so creating a request and queueing it is one
write, never a dual write to a database and a broker.

Revision ID: 0019
Revises: 0018
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app.backtest_requests (
            id               bigserial PRIMARY KEY,
            idempotency_key  text NOT NULL UNIQUE CHECK (length(idempotency_key) BETWEEN 8 AND 255),
            request_hash     text NOT NULL,
            snapshot_id      text NOT NULL,
            config           jsonb NOT NULL,
            seed             integer NOT NULL,
            status           text NOT NULL DEFAULT 'queued'
                             CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
            backtest_run_id  bigint REFERENCES derived.backtest_runs(id),
            error            text,
            attempts         integer NOT NULL DEFAULT 0,
            claimed_at       timestamptz,
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now(),
            CHECK ((status = 'succeeded') = (backtest_run_id IS NOT NULL))
        )
    """)
    op.execute(
        "CREATE INDEX backtest_requests_queue ON app.backtest_requests (id) "
        "WHERE status IN ('queued', 'running')"
    )


def downgrade() -> None:
    op.execute("DROP TABLE app.backtest_requests")
