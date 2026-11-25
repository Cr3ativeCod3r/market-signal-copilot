"""Derived: backtest runs keyed by their inputs.

Revision ID: 0013
Revises: 0012
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE derived.backtest_runs (
            id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            cache_key     text NOT NULL UNIQUE,
            snapshot_id   text NOT NULL,
            config        jsonb NOT NULL,
            code_version  text NOT NULL,
            seed          integer NOT NULL,
            metrics       jsonb NOT NULL,
            created_at    timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        COMMENT ON TABLE derived.backtest_runs IS
        'A run is a pure function of (snapshot_id, config, code_version, seed); cache_key
         hashes the four. Rows are never updated: new code means a new key.'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE derived.backtest_runs")
