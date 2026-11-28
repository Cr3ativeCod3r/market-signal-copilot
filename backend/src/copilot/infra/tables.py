"""SQLAlchemy Core table definitions mirroring the Alembic migrations.

Migrations are the source of truth for DDL. These definitions exist only
to build typed queries, and an integration test checks they match the
migrated database.
"""

from sqlalchemy import (
    REAL,
    BigInteger,
    Boolean,
    Column,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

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
    Column("known_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="raw",
)

provider_payloads = Table(
    "provider_payloads",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("source", Text, nullable=False),
    Column("endpoint", Text, nullable=False),
    Column("request_params", JSONB, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("parser_version", Integer, nullable=False),
    Column("known_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="raw",
)

price_bars = Table(
    "price_bars",
    metadata,
    Column("instrument_id", Integer, ForeignKey("raw.instruments.id"), primary_key=True),
    Column("bar_date", Date, primary_key=True),
    Column("open", Numeric(18, 6), nullable=False),
    Column("high", Numeric(18, 6), nullable=False),
    Column("low", Numeric(18, 6), nullable=False),
    Column("close", Numeric(18, 6), nullable=False),
    Column("adj_close", Numeric(18, 6)),
    Column("volume", BigInteger, nullable=False),
    Column("source", Text, primary_key=True),
    Column("payload_id", BigInteger, ForeignKey("raw.provider_payloads.id")),
    Column("known_at", DateTime(timezone=True), primary_key=True, server_default=func.now()),
    schema="raw",
)

quarantine = Table(
    "quarantine",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("source", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("record", JSONB, nullable=False),
    Column("reason", Text, nullable=False),
    Column("payload_id", BigInteger, ForeignKey("raw.provider_payloads.id")),
    Column("known_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="raw",
)

job_runs = Table(
    "job_runs",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("pipeline", Text, nullable=False),
    Column("partition_key", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("attempt", Integer, nullable=False, server_default="1"),
    Column("checkpoint", JSONB, nullable=False),
    Column("fencing_token", BigInteger),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("error", Text),
    schema="ops",
)

news_articles = Table(
    "news_articles",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("url_hash", Text, nullable=False, unique=True),
    Column("title_key", Text, nullable=False),
    Column("url", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("summary", Text, nullable=False, server_default=""),
    Column("publisher", Text),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("source", Text, nullable=False),
    Column("payload_id", BigInteger, ForeignKey("raw.provider_payloads.id")),
    Column("known_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="raw",
)

news_mentions = Table(
    "news_mentions",
    metadata,
    Column("article_id", BigInteger, ForeignKey("raw.news_articles.id"), primary_key=True),
    Column("instrument_id", Integer, ForeignKey("raw.instruments.id"), primary_key=True),
    schema="raw",
)

corporate_events = Table(
    "corporate_events",
    metadata,
    Column("accession", Text, primary_key=True),
    Column("instrument_id", Integer, ForeignKey("raw.instruments.id"), nullable=False),
    Column("form", Text, nullable=False),
    Column("items", ARRAY(Text), nullable=False),
    Column("filed_at", DateTime(timezone=True), nullable=False),
    Column("url", Text, nullable=False),
    Column("known_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="raw",
)

macro_observations = Table(
    "macro_observations",
    metadata,
    Column("series_id", Text, primary_key=True),
    Column("observation_date", Date, primary_key=True),
    Column("vintage_date", Date, primary_key=True),
    Column("value", Float),
    Column("source", Text, nullable=False),
    Column("payload_id", BigInteger, ForeignKey("raw.provider_payloads.id")),
    Column("known_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="raw",
)

sentiment_scores = Table(
    "sentiment_scores",
    metadata,
    Column("article_id", BigInteger, ForeignKey("raw.news_articles.id"), primary_key=True),
    Column("model_version", Text, primary_key=True),
    Column("label", Text, nullable=False),
    Column("positive", REAL, nullable=False),
    Column("negative", REAL, nullable=False),
    Column("neutral", REAL, nullable=False),
    Column("score", REAL, nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="derived",
)

features = Table(
    "features",
    metadata,
    Column("instrument_id", Integer, ForeignKey("raw.instruments.id"), primary_key=True),
    Column("as_of_date", Date, primary_key=True),
    Column("feature_set_version", Text, primary_key=True),
    Column("version", Integer, primary_key=True, server_default="1"),
    Column("values", JSONB, nullable=False),
    Column("missing", ARRAY(Text), nullable=False, server_default="{}"),
    Column("incomplete", Boolean, Computed("cardinality(missing) > 0")),
    Column("pipeline_version", Text, nullable=False),
    Column("input_snapshot_id", Text, nullable=False),
    Column("knowledge_cutoff", DateTime(timezone=True), nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="derived",
)

backtest_runs = Table(
    "backtest_runs",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("cache_key", Text, nullable=False, unique=True),
    Column("snapshot_id", Text, nullable=False),
    Column("config", JSONB, nullable=False),
    Column("code_version", Text, nullable=False),
    Column("seed", Integer, nullable=False),
    Column("metrics", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="derived",
)

backtest_requests = Table(
    "backtest_requests",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("idempotency_key", Text, nullable=False, unique=True),
    Column("request_hash", Text, nullable=False),
    Column("snapshot_id", Text, nullable=False),
    Column("config", JSONB, nullable=False),
    Column("seed", Integer, nullable=False),
    Column("status", Text, nullable=False, server_default="queued"),
    Column("backtest_run_id", BigInteger, ForeignKey("derived.backtest_runs.id")),
    Column("error", Text),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("claimed_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="app",
)

watchlists = Table(
    "watchlists",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("idempotency_key", Text, nullable=False, unique=True),
    Column("request_hash", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("symbols", ARRAY(Text), nullable=False),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="app",
)

data_quality_runs = Table(
    "data_quality_runs",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("as_of_date", Date, nullable=False),
    Column("summary", JSONB, nullable=False),
    Column("checked_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="ops",
)

data_quality_issues = Table(
    "data_quality_issues",
    metadata,
    Column("run_id", BigInteger, ForeignKey("ops.data_quality_runs.id"), primary_key=True),
    Column("check_name", Text, primary_key=True),
    Column("symbol", Text, primary_key=True),
    Column("session", Date, primary_key=True),
    Column("detail", JSONB, nullable=False),
    schema="ops",
)

outbox = Table(
    "outbox",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("event_type", Text, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="app",
)

signals = Table(
    "signals",
    metadata,
    Column("instrument_id", Integer, ForeignKey("raw.instruments.id"), primary_key=True),
    Column("as_of_date", Date, primary_key=True),
    Column("model_version", Text, primary_key=True),
    Column("direction", Text, nullable=False),
    Column("score", Float, nullable=False),
    Column("prob", Float),
    Column("incomplete", Boolean, nullable=False),
    Column("feature_version", Integer, nullable=False),
    Column("input_snapshot_id", Text, nullable=False),
    Column("pipeline_version", Text, nullable=False),
    Column("knowledge_cutoff", DateTime(timezone=True), nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # Risk and size (0017). NULL on signals@1 rows; required from signals@2.
    Column("vol_forecast", Float),
    Column("vol_source", Text),
    Column("var_confidence", Float),
    Column("var", Float),
    Column("cvar", Float),
    Column("stop_price", Float),
    Column("stop_distance", Float),
    Column("weight", Float),
    Column("drawdown_at_stop", Float),
    schema="derived",
)


# Read models (materialized views), in their own MetaData so nothing ever
# tries to create them as tables. Their DDL lives in the migrations.
views = MetaData()

signal_dashboard = Table(
    "signal_dashboard",
    views,
    Column("instrument_id", Integer),
    Column("symbol", Text),
    Column("name", Text),
    Column("sector", Text),
    Column("as_of_date", Date),
    Column("model_version", Text),
    Column("direction", Text),
    Column("score", Float),
    Column("prob", Float),
    Column("incomplete", Boolean),
    Column("last_bar_date", Date),
    Column("last_close", Numeric(18, 6)),
    Column("mom_12_1", Float),
    Column("rsi_14", Float),
    Column("vol_21d", Float),
    Column("sentiment", Float),
    Column("weight", Float),
    Column("vol_forecast", Float),
    Column("vol_source", Text),
    Column("var_confidence", Float),
    Column("var", Float),
    Column("cvar", Float),
    Column("stop_price", Float),
    Column("stop_distance", Float),
    Column("drawdown_at_stop", Float),
    Column("knowledge_cutoff", DateTime(timezone=True)),
    Column("computed_at", DateTime(timezone=True)),
    schema="derived",
)
