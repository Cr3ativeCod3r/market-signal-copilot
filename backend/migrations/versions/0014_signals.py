"""Derived: daily signals per instrument and model.

Revision ID: 0014
Revises: 0013
"""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE derived.signals (
            instrument_id      integer NOT NULL REFERENCES raw.instruments(id),
            as_of_date         date NOT NULL,
            model_version      text NOT NULL,
            direction          text NOT NULL CHECK (direction IN ('long', 'neutral', 'avoid')),
            score              double precision NOT NULL,
            prob               double precision CHECK (prob BETWEEN 0 AND 1),
            incomplete         boolean NOT NULL,
            feature_version    integer NOT NULL,
            input_snapshot_id  text NOT NULL,
            pipeline_version   text NOT NULL,
            knowledge_cutoff   timestamptz NOT NULL,
            computed_at        timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (instrument_id, as_of_date, model_version)
        )
    """)
    op.execute("""
        COMMENT ON TABLE derived.signals IS
        'Rebuildable from derived.features. feature_version and input_snapshot_id point at
         the exact feature row a signal was computed from.'
    """)
    op.execute("CREATE INDEX signals_by_date ON derived.signals (as_of_date, model_version)")


def downgrade() -> None:
    op.execute("DROP TABLE derived.signals")
