"""SQLAlchemy Core table definitions mirroring the Alembic migrations.

Migrations are the source of truth for DDL. These definitions exist only
to build typed queries, and an integration test checks they match the
migrated database.
"""

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
)

metadata = MetaData()

instruments = Table(
    "instruments",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("symbol", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("cik", Integer),
    Column("exchange", Text),
    Column("sector", Text),
    Column("is_etf", Boolean, nullable=False),
    Column("sp500_added", Date),
    Column("sp500_removed", Date),
    Column("known_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    schema="raw",
)
