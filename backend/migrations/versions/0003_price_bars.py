"""Raw provider payloads and bitemporal daily price bars.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE raw.provider_payloads (
            id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source          text NOT NULL,
            endpoint        text NOT NULL,
            request_params  jsonb NOT NULL DEFAULT '{}',
            payload         jsonb NOT NULL,
            parser_version  integer NOT NULL,
            known_at        timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE raw.price_bars (
            instrument_id  integer NOT NULL REFERENCES raw.instruments(id),
            bar_date       date NOT NULL,
            open           numeric(18, 6) NOT NULL,
            high           numeric(18, 6) NOT NULL,
            low            numeric(18, 6) NOT NULL,
            close          numeric(18, 6) NOT NULL,
            adj_close      numeric(18, 6),
            volume         bigint NOT NULL,
            source         text NOT NULL,
            payload_id     bigint REFERENCES raw.provider_payloads(id),
            known_at       timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (instrument_id, bar_date, source, known_at),
            CONSTRAINT prices_positive CHECK (open > 0 AND high > 0 AND low > 0 AND close > 0),
            CONSTRAINT high_low_range CHECK (
                high >= low AND high >= open AND high >= close AND low <= open AND low <= close
            ),
            CONSTRAINT volume_non_negative CHECK (volume >= 0)
        )
    """)
    # "Latest version as of t" lookups walk (instrument, date) then newest known_at first.
    op.execute("""
        CREATE INDEX price_bars_point_in_time
        ON raw.price_bars (instrument_id, bar_date DESC, known_at DESC)
        INCLUDE (close, adj_close, volume)
    """)
    op.execute("""
        COMMENT ON TABLE raw.price_bars IS
        'Bitemporal: bar_date is event time, known_at is when we learned it (set by the DB).
         Append-only: a provider revision is a new row with a later known_at.'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE raw.price_bars")
    op.execute("DROP TABLE raw.provider_payloads")
