"""Read model for the signals screen: a materialized view (DDIA ch. 3, 4, 12).

One row per (instrument, model): the newest signal, the feature values
it was computed from and the newest close. Refreshed CONCURRENTLY after
each signal run, so readers are never blocked; the unique index is what
makes a concurrent refresh possible.

Revision ID: 0015
Revises: 0014
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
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
         AND f.feature_set_version = 'v1'
        LEFT JOIN latest_bar b ON b.instrument_id = s.instrument_id
        WITH DATA
    """)
    op.execute(
        "CREATE UNIQUE INDEX signal_dashboard_key "
        "ON derived.signal_dashboard (instrument_id, model_version)"
    )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW derived.signal_dashboard")
