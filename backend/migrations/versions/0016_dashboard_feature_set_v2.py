"""Point the signal dashboard at feature set v2.

The view joins the feature row each signal came from, and signals are now
built on feature set v2. A materialized view can't be altered in place, so
it is dropped and recreated (a cache: nothing is lost).

Revision ID: 0016
Revises: 0015
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

VIEW = """
        CREATE MATERIALIZED VIEW derived.signal_dashboard AS
        WITH latest_signal AS (
            SELECT DISTINCT ON (instrument_id, model_version) *
            FROM derived.signals
            ORDER BY instrument_id, model_version, as_of_date DESC
        ),
        latest_bar AS (
            SELECT DISTINCT ON (instrument_id)
                   instrument_id, bar_date, close, adj_close
            FROM raw.price_bars
            ORDER BY instrument_id, bar_date DESC,
                     CASE source WHEN 'tiingo' THEN 0 WHEN 'yfinance' THEN 1 ELSE 99 END,
                     known_at DESC
        )
        SELECT
            s.instrument_id,
            i.symbol,
            i.name,
            i.sector,
            s.as_of_date,
            s.model_version,
            s.direction,
            s.score,
            s.prob,
            s.incomplete,
            b.bar_date AS last_bar_date,
            b.close AS last_close,
            (f.values ->> 'mom_12_1')::double precision AS mom_12_1,
            (f.values ->> 'rsi_14')::double precision AS rsi_14,
            (f.values ->> 'vol_21d')::double precision AS vol_21d,
            (f.values ->> 'sentiment')::double precision AS sentiment,
            s.knowledge_cutoff,
            s.computed_at
        FROM latest_signal s
        JOIN raw.instruments i ON i.id = s.instrument_id
        JOIN derived.features f
          ON f.instrument_id = s.instrument_id
         AND f.as_of_date = s.as_of_date
         AND f.version = s.feature_version
         AND f.feature_set_version = '{feature_set}'
        LEFT JOIN latest_bar b ON b.instrument_id = s.instrument_id
        WITH DATA
"""


def _recreate(feature_set: str) -> None:
    op.execute("DROP MATERIALIZED VIEW derived.signal_dashboard")
    op.execute(VIEW.format(feature_set=feature_set))
    op.execute(
        "CREATE UNIQUE INDEX signal_dashboard_key "
        "ON derived.signal_dashboard (instrument_id, model_version)"
    )


def upgrade() -> None:
    _recreate("v2")


def downgrade() -> None:
    _recreate("v1")
