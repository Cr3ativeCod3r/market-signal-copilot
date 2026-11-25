"""Derived: point-in-time feature store with lineage.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE derived.features (
            instrument_id        integer NOT NULL REFERENCES raw.instruments(id),
            as_of_date           date NOT NULL,
            feature_set_version  text NOT NULL,
            version              integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            values               jsonb NOT NULL,
            pipeline_version     text NOT NULL,
            input_snapshot_id    text NOT NULL,
            knowledge_cutoff     timestamptz NOT NULL,
            computed_at          timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (instrument_id, as_of_date, feature_set_version, version)
        )
    """)
    op.execute("""
        COMMENT ON TABLE derived.features IS
        'Rebuildable from raw. A row for as_of_date T uses facts with event time up to the
         close of T that were known by knowledge_cutoff. Lineage: pipeline_version,
         input_snapshot_id (hash of the raw inputs read), computed_at.'
    """)
    op.execute(
        "CREATE INDEX features_by_date ON derived.features (as_of_date, feature_set_version)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE derived.features")
