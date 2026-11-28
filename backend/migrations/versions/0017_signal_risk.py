"""Derived: risk and position size on every signal.

Expand-only: new nullable columns, so signals@1 rows stay valid and old
readers keep working. A CHECK makes the rule "no signal without risk"
part of the schema: every row from signals@2 on must carry a weight in
[0, 1]. PostgreSQL orders NaN above every number, so the range check
also rejects a NaN weight.

Revision ID: 0017
Revises: 0016
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

COLUMNS = (
    "vol_forecast", "vol_source", "var_confidence", "var", "cvar",
    "stop_price", "stop_distance", "weight", "drawdown_at_stop",
)  # fmt: skip


def upgrade() -> None:
    op.execute("""
        ALTER TABLE derived.signals
            ADD COLUMN vol_forecast      double precision CHECK (vol_forecast > 0),
            ADD COLUMN vol_source        text CHECK (vol_source IN ('model', 'ewma')),
            ADD COLUMN var_confidence    double precision CHECK (var_confidence > 0 AND var_confidence < 1),
            ADD COLUMN var               double precision,
            ADD COLUMN cvar              double precision CHECK (cvar >= var),
            ADD COLUMN stop_price        double precision CHECK (stop_price > 0),
            ADD COLUMN stop_distance     double precision CHECK (stop_distance > 0 AND stop_distance < 1),
            ADD COLUMN weight            double precision CHECK (weight BETWEEN 0 AND 1),
            ADD COLUMN drawdown_at_stop  double precision CHECK (drawdown_at_stop >= 0),
            ADD CONSTRAINT signals_carry_risk
                CHECK (pipeline_version = 'signals@1' OR (weight IS NOT NULL AND var_confidence IS NOT NULL))
    """)  # noqa: E501


def downgrade() -> None:
    op.execute("ALTER TABLE derived.signals DROP CONSTRAINT signals_carry_risk")
    for column in COLUMNS:
        op.execute(f"ALTER TABLE derived.signals DROP COLUMN {column}")
