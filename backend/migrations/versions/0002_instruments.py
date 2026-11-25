"""Instruments (reference data).

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE raw.instruments (
            id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            symbol       text NOT NULL UNIQUE,
            name         text NOT NULL,
            cik          integer,
            exchange     text,
            sector       text,
            is_etf       boolean NOT NULL DEFAULT false,
            sp500_added  date,
            sp500_removed date,
            known_at     timestamptz NOT NULL DEFAULT now(),
            updated_at   timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT symbol_is_upper CHECK (symbol = upper(symbol)),
            CONSTRAINT membership_order CHECK (
                sp500_removed IS NULL OR sp500_added IS NULL OR sp500_removed >= sp500_added
            )
        )
    """)
    op.execute("""
        COMMENT ON TABLE raw.instruments IS
        'Dimension table, upserted by symbol. Removed S&P 500 members are kept
         (sp500_removed set) to limit survivorship bias.'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE raw.instruments")
