"""Typed application settings loaded from the environment (12-factor).

Every tunable value lives here, so no URL, limit or secret is hardcoded
elsewhere in the codebase.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration.

    Values come from environment variables prefixed with ``COPILOT_``
    (or a local ``.env`` file). Secrets use ``SecretStr`` so they never
    appear in logs or reprs.
    """

    model_config = SettingsConfigDict(
        env_prefix="COPILOT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+asyncpg://copilot:copilot@localhost:5432/copilot"),
    )
    redis_url: RedisDsn = Field(default=RedisDsn("redis://localhost:6379/0"))

    tiingo_api_key: SecretStr | None = None
    finnhub_api_key: SecretStr | None = None
    marketaux_api_key: SecretStr | None = None
    fred_api_key: SecretStr | None = None
    llm_base_url: str = Field(
        default="http://localhost:11434",
        description="Ollama server for /explain. In Docker: http://host.docker.internal:11434.",
    )
    llm_model: str = Field(
        default="qwen3:4b", description="Ollama model for /explain; must support tool calling."
    )
    llm_think: bool | None = Field(
        default=False,
        description="Thinking mode for models that have one; None keeps the model's default.",
    )
    llm_max_tokens: int = Field(default=1_024, description="Output cap per model turn.")
    llm_context_tokens: int = Field(
        default=16_384,
        description="Context window. Ollama's small default silently truncates long prompts.",
    )
    llm_temperature: float = Field(default=0.0, description="0 keeps explanations repeatable.")
    llm_timeout_seconds: float = Field(
        default=120.0, description="Read timeout between streamed chunks; covers a cold load."
    )
    explain_signal_model: str = Field(
        default="baseline@1", description="Signal model whose output /explain describes."
    )
    explain_news_days: int = Field(default=7, description="Default news look-back for get_news.")
    explain_max_tool_rounds: int = Field(
        default=1, description="Model turns that may call tools before it must answer."
    )
    explain_prefetch_tools: list[str] = Field(
        default=["get_signal", "get_risk", "get_news", "get_backtest"],
        description="Tools the service reads before the model starts; the rest the model may call.",
    )
    explain_gather_max_tokens: int = Field(
        default=256, description="Output cap for a tool-picking turn; its prose is discarded."
    )
    explain_max_concurrency: int = Field(
        default=2, description="Explanations generated at once; more get 503 (load shedding)."
    )
    explain_retry_after_seconds: int = Field(
        default=20, description="Retry-After sent with a shed /explain request."
    )
    audit_window_sessions: int = Field(default=20, description="Sessions the data audit checks.")
    audit_sample_size: int = Field(
        default=10, description="Symbols re-fetched from a second provider per audit."
    )
    audit_divergence_threshold: float = Field(
        default=0.005, description="Close gap between sources that counts as an issue (0.5%)."
    )
    audit_max_daily_move: float = Field(
        default=0.4, description="Adjusted daily move flagged as a likely split or bad print."
    )
    events_poll_seconds: float = Field(
        default=2.0, description="How often an /v1/events stream checks the outbox."
    )
    events_max_stream_seconds: float = Field(
        default=300.0,
        description="Stream lifetime; clients reconnect with Last-Event-ID and miss nothing.",
    )
    explain_max_headlines: int = Field(
        default=10, description="Most headlines get_news hands the model, to bound its prompt."
    )
    model_dir: str = Field(default="data/models", description="Exported ML models (gitignored).")
    rate_limits: dict[str, list[tuple[int, float]]] = Field(
        default={
            # Free tiers, with headroom below the published limits:
            "tiingo": [(45, 3600), (900, 86400)],  # 50/h, 1000/day (and 500 symbols/month)
            "yfinance": [(30, 60)],  # self-imposed: Yahoo publishes no limit
            "finnhub": [(30, 60)],  # 60/min
            "marketaux": [(80, 86400)],  # 100/day
            "sec_edgar": [(8, 1)],  # 10/s
            "fred": [(60, 60)],  # 120/min
        },
        description="Per provider: list of (capacity, window_seconds) token buckets.",
    )
    sentiment_model_version: str = Field(
        default="ProsusAI/finbert@torch",
        description="Which sentiment scores feed the features (model_version in derived).",
    )
    snapshot_dir: str = Field(
        default="data/snapshots", description="Parquet snapshots (gitignored)."
    )
    benchmark_symbol: str = Field(
        default="SPY", description="Buy-and-hold benchmark for backtests."
    )
    macro_series: list[str] = Field(
        default=["VIXCLS", "T10Y2Y", "DFF"],
        description="FRED series for the macro regime: VIX close, 10Y-2Y spread, Fed funds.",
    )
    api_max_bar_sessions: int = Field(
        default=2_600,
        description="Most bars one request may return (about 10 years), to bound response size.",
    )
    api_page_size_max: int = Field(default=200, description="Largest page a list endpoint returns.")
    watchlist_max_symbols: int = Field(default=100, description="Largest watchlist allowed.")
    backtest_claim_timeout_seconds: int = Field(
        default=2 * 3600,
        description="A running backtest request silent this long is reclaimed.",
    )
    backtest_max_attempts: int = Field(default=3, description="Claims before giving a request up.")
    contact_user_agent: str = Field(
        default="market-signal-copilot/0.1",
        description=(
            "User-Agent for SEC EDGAR and Wikipedia. Both require contact details, "
            'e.g. "market-signal-copilot/0.1 (you@example.com)". Without them they return 403.'
        ),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance (cached)."""
    return Settings()
