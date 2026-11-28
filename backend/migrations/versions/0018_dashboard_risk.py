"""Add risk and size to the signal dashboard, and an index for paging it.

signals@2 rows carry risk (0017); the read model exposes it so the API
serves it from one indexed read. The view is a cache, so it is dropped
and recreated. The extra index matches GET /v1/signals: one session and
model, ordered by score with the symbol as a tie-breaker, which is what
keyset (cursor) pagination walks.

Revision ID: 0018
Revises: 0017
"""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

VIEW_WITH_RISK = """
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
            s.weight,
            s.vol_forecast,
            s.vol_source,
            s.var_confidence,
            s.var,
            s.cvar,
            s.stop_price,
            s.stop_distance,
            s.drawdown_at_stop,
            s.knowledge_cutoff,
            s.computed_at
        FROM latest_signal s
        JOIN raw.instruments i ON i.id = s.instrument_id
        JOIN derived.features f
          ON f.instrument_id = s.instrument_id
         AND f.as_of_date = s.as_of_date
         AND f.version = s.feature_version
         AND f.feature_set_version = 'v2'
        LEFT JOIN latest_bar b ON b.instrument_id = s.instrument_id
        WITH DATA
"""

VIEW_WITHOUT_RISK = """
        CREATE MATERIALIZED VIEW derived.signal_dashboard AS
        WITH latest_signal AS (
            SELECT DISTINCT ON (instrument_id, model_version)
                   instrument_id, as_of_date, model_version, direction, score, prob,
                   incomplete, feature_version, input_snapshot_id, pipeline_version,
                   knowledge_cutoff, computed_at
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
         AND f.feature_set_version = 'v2'
        LEFT JOIN latest_bar b ON b.instrument_id = s.instrument_id
        WITH DATA
"""


def _recreate(view: str) -> None:
    op.execute("DROP MATERIALIZED VIEW derived.signal_dashboard")
    op.execute(view)
    op.execute(
        "CREATE UNIQUE INDEX signal_dashboard_key "
        "ON derived.signal_dashboard (instrument_id, model_version)"
    )


def upgrade() -> None:
    _recreate(VIEW_WITH_RISK)
    op.execute(
        "CREATE INDEX signal_dashboard_page "
        "ON derived.signal_dashboard (as_of_date, model_version, score DESC, symbol)"
    )


def downgrade() -> None:
    # Explicit columns, not ``*``: PostgreSQL expands ``*`` when a view is
    # created, so a ``*`` view would pin 0017's columns and block its downgrade.
    _recreate(VIEW_WITHOUT_RISK)
