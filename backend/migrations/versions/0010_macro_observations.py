"""Macro observations with ALFRED vintages.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE raw.macro_observations (
            series_id         text NOT NULL,
            observation_date  date NOT NULL,
            vintage_date      date NOT NULL,
            value             double precision,
            source            text NOT NULL,
            payload_id        bigint REFERENCES raw.provider_payloads(id),
            known_at          timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (series_id, observation_date, vintage_date),
            CONSTRAINT vintage_not_before_observation CHECK (vintage_date >= observation_date)
        )
    """)
    op.execute("""
        COMMENT ON TABLE raw.macro_observations IS
        'Three time axes: observation_date is event time, vintage_date is when the
         value was first published (ALFRED realtime_start), known_at is when we fetched it.
         A revision is a new vintage row. NULL value = published as missing.'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE raw.macro_observations")
