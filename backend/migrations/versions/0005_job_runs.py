"""Job bookkeeping for checkpointed pipelines.

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ops.job_runs (
            id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            pipeline       text NOT NULL,
            partition_key  text NOT NULL,
            status         text NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
            attempt        integer NOT NULL DEFAULT 1,
            checkpoint     jsonb NOT NULL DEFAULT '{"done": []}',
            fencing_token  bigint,
            started_at     timestamptz NOT NULL DEFAULT now(),
            finished_at    timestamptz,
            error          text
        )
    """)
    op.execute("CREATE INDEX job_runs_partition ON ops.job_runs (pipeline, partition_key, id DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE ops.job_runs")
