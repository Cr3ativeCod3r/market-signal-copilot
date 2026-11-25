"""Corporate events from SEC 8-K filings.

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE raw.corporate_events (
            accession      text PRIMARY KEY,
            instrument_id  integer NOT NULL REFERENCES raw.instruments(id),
            form           text NOT NULL,
            items          text[] NOT NULL DEFAULT '{}',
            filed_at       timestamptz NOT NULL,
            url            text NOT NULL,
            known_at       timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute(
        "CREATE INDEX corporate_events_instrument ON raw.corporate_events (instrument_id, filed_at)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE raw.corporate_events")
