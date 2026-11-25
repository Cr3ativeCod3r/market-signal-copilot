"""Fencing tokens for job partitions.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE ops.fencing_token_seq")
    op.execute("""
        CREATE TABLE ops.partition_fence (
            pipeline           text NOT NULL,
            partition_key      text NOT NULL,
            last_fencing_token bigint NOT NULL,
            PRIMARY KEY (pipeline, partition_key)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE ops.partition_fence")
    op.execute("DROP SEQUENCE ops.fencing_token_seq")
