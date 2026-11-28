"""App: transactional outbox for change notifications.

When the worker publishes new signals, the UI should refresh. Writing
the data and then sending a message elsewhere is a dual write: a crash
between the two loses the message (DDIA ch. 12). Instead the event is a
row inserted in the same transaction as the change, so it exists if and
only if the change committed. Readers tail the table by id, like a log.

Revision ID: 0021
Revises: 0020
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app.outbox (
            id          bigserial PRIMARY KEY,
            event_type  text NOT NULL CHECK (event_type ~ '^[a-z_]+$'),
            payload     jsonb NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE app.outbox")
