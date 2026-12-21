"""Configuration management using pydantic-settings."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Reddit API
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = "crypto_sentiment_crawler/1.0"

    # Whale Alert
    whale_alert_api_key: str = ""

    # Etherscan
    etherscan_api_key: str = ""

    # Twitter/X API (optional - for reliable access)
    twitter_bearer_token: str = ""

    # OpenRouter (embeddings + optional LLM scoring)
    openrouter_api_key: str = ""

    # Embedding backend for sentiment scoring.
    #   backend="local"        → uses EMBEDDING_MODEL via sentence-transformers
    #   backend="openrouter"   → calls OpenRouter /embeddings (needs OPENROUTER_API_KEY)
    # OpenRouter is opt-in: set EMBEDDING_BACKEND=openrouter explicitly.
    embedding_backend: str = "local"
    embedding_model: str = "all-MiniLM-L6-v2"

    # Optional LLM structured sentiment scoring via OpenRouter /chat/completions.
    # Opt-in: set LLM_SENTIMENT_ENABLED=true alongside OPENROUTER_API_KEY.
    llm_sentiment_enabled: bool = False
    llm_sentiment_model: str = "openai/gpt-4o-mini"

    # Optional TypeSafe Jev decision-model scoring via OpenRouter /decisions.
    # Opt-in: set JEV_SENTIMENT_ENABLED=true alongside OPENROUTER_API_KEY.
    # Takes precedence over LLM chat scoring when both are enabled.
    jev_sentiment_enabled: bool = False
    jev_sentiment_model: str = "~typesafe/jev-latest"
    jev_relevance_threshold: float = 0.5

    # Database
    database_path: str = "data/sentiment.db"

    # Tracked coins
    tracked_coins: str = "BTC,ETH,SOL,BNB,XRP,ADA,DOGE,AVAX,DOT,LINK"

    # Reddit crawl pacing. Reddit bills HTML pages against a ~100 unit /
    # 10 minute session budget, and every page (listing or thread) costs
    # roughly a dozen units. Two thread fetches per crawl (plus the listing)
    # leave ~40% headroom for retries and the weekly discovery job.
    reddit_max_thread_fetches: int = 2
    # How far back to look for already-stored posts (thread-fetch dedupe).
    reddit_known_url_lookback_hours: int = 48

    # Collector intervals (seconds)
    price_interval: int = 300
    reddit_interval: int = 600
    onchain_interval: int = 120
    fear_greed_interval: int = 14400

    # Logging
    log_level: str = "INFO"

    @property
    def coins_list(self) -> list[str]:
        """Get tracked coins as a list."""
        return [c.strip().upper() for c in self.tracked_coins.split(",")]

    @property
    def db_path(self) -> Path:
        """Get database path as Path object."""
        return Path(self.database_path)


settings = Settings()
