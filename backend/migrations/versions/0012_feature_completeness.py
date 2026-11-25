"""Feature completeness: which sources were lagging when a row was computed.

Additive (expand-only): existing rows read as complete.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE derived.features ADD COLUMN missing text[] NOT NULL DEFAULT '{}'")
    op.execute("""
        ALTER TABLE derived.features
        ADD COLUMN incomplete boolean GENERATED ALWAYS AS (cardinality(missing) > 0) STORED
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE derived.features DROP COLUMN incomplete")
    op.execute("ALTER TABLE derived.features DROP COLUMN missing")
