"""News articles and ticker mentions.

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE raw.news_articles (
            id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            url_hash      text NOT NULL UNIQUE,
            title_key     text NOT NULL,
            url           text NOT NULL,
            title         text NOT NULL,
            summary       text NOT NULL DEFAULT '',
            publisher     text,
            published_at  timestamptz NOT NULL,
            source        text NOT NULL,
            payload_id    bigint REFERENCES raw.provider_payloads(id),
            known_at      timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT title_not_empty CHECK (length(trim(title)) > 0)
        )
    """)
    op.execute("""
        COMMENT ON TABLE raw.news_articles IS
        'Bitemporal: published_at is event time, known_at is when we fetched it.
         Point-in-time features must filter on known_at, not published_at.'
    """)
    op.execute("CREATE INDEX news_title_key ON raw.news_articles (title_key, published_at)")
    op.execute("CREATE INDEX news_known_at ON raw.news_articles (known_at)")
    op.execute("""
        CREATE TABLE raw.news_mentions (
            article_id     bigint NOT NULL REFERENCES raw.news_articles(id) ON DELETE CASCADE,
            instrument_id  integer NOT NULL REFERENCES raw.instruments(id),
            PRIMARY KEY (article_id, instrument_id)
        )
    """)
    op.execute("CREATE INDEX news_mentions_instrument ON raw.news_mentions (instrument_id)")


def downgrade() -> None:
    op.execute("DROP TABLE raw.news_mentions")
    op.execute("DROP TABLE raw.news_articles")
