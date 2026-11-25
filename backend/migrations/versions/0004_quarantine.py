"""Quarantine for rejected records.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE raw.quarantine (
            id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source      text NOT NULL,
            kind        text NOT NULL,
            record      jsonb NOT NULL,
            reason      text NOT NULL,
            payload_id  bigint REFERENCES raw.provider_payloads(id),
            known_at    timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE raw.quarantine")
