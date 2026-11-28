"""Ops: results of the nightly data quality audit.

Integrity constraints keep malformed records out; this audit looks for
what they can't see (missing sessions, unadjusted splits, sources that
disagree) and keeps every run's findings, so the admin screen shows the
latest report and trends stay visible (DDIA ch. 13: trust, but verify).

Revision ID: 0022
Revises: 0021
"""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ops.data_quality_runs (
            id           bigserial PRIMARY KEY,
            as_of_date   date NOT NULL,
            summary      jsonb NOT NULL,
            checked_at   timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE ops.data_quality_issues (
            run_id   bigint NOT NULL REFERENCES ops.data_quality_runs (id) ON DELETE CASCADE,
            check_name text NOT NULL
                CHECK (check_name IN ('missing_session', 'price_jump', 'source_divergence')),
            symbol   text NOT NULL,
            session  date NOT NULL,
            detail   jsonb NOT NULL DEFAULT '{}',
            PRIMARY KEY (run_id, check_name, symbol, session)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE ops.data_quality_issues")
    op.execute("DROP TABLE ops.data_quality_runs")
