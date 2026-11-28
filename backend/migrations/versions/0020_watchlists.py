"""App: watchlists, updated with optimistic concurrency.

Two tabs editing one watchlist must not silently overwrite each other
(a lost update, DDIA ch. 8). Every row carries a version; the API
exposes it as an ETag, and an update only applies WHERE version is the
one the client read (compare-and-set). Creation is idempotent by key,
like every mutating endpoint.

Revision ID: 0020
Revises: 0019
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app.watchlists (
            id               bigserial PRIMARY KEY,
            idempotency_key  text NOT NULL UNIQUE CHECK (length(idempotency_key) BETWEEN 8 AND 255),
            request_hash     text NOT NULL,
            name             text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
            symbols          text[] NOT NULL,
            version          integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at       timestamptz NOT NULL DEFAULT now(),
            updated_at       timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE app.watchlists")
