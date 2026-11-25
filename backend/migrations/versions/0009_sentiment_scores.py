"""Derived: sentiment per article and model version.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE derived.sentiment_scores (
            article_id     bigint NOT NULL REFERENCES raw.news_articles(id) ON DELETE CASCADE,
            model_version  text NOT NULL,
            label          text NOT NULL CHECK (label IN ('positive', 'negative', 'neutral')),
            positive       real NOT NULL,
            negative       real NOT NULL,
            neutral        real NOT NULL,
            score          real NOT NULL CHECK (score BETWEEN -1 AND 1),
            computed_at    timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (article_id, model_version)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE derived.sentiment_scores")
