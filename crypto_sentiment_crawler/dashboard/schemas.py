"""Pydantic schemas for dashboard API responses."""

from typing import Optional

from pydantic import BaseModel


class CoinPrice(BaseModel):
    """Price data for a specific coin."""

    coin: str
    price: Optional[float] = None
    change_24h: Optional[float] = None
    change_7d: Optional[float] = None
    change_30d: Optional[float] = None


class DashboardSummary(BaseModel):
    """Current dashboard summary metrics."""

    # Server response time. Kept for API compatibility; use as_of / *_as_of for
    # the observation times of the underlying inputs.
    timestamp: str
    as_of: Optional[str] = None
    sentiment_as_of: Optional[str] = None
    market_as_of: Optional[str] = None
    price_as_of: Optional[str] = None
    # Core metrics
    sentiment_score: float
    sentiment_state: str  # "Bullish", "Bearish", "Neutral"
    fear_greed_index: Optional[int] = None
    fear_greed_label: str = "Unknown"  # "Extreme Fear", "Fear", "Neutral", "Greed", "Extreme Greed"
    # Volatility
    volatility_24h: Optional[float] = None
    volatility_state: str = "Unknown"  # "Low", "Moderate", "High", "Extreme"
    # Price info
    btc_price: Optional[float] = None
    btc_change_24h: Optional[float] = None
    btc_change_7d: Optional[float] = None
    # Multi-dimensional signals (renamed to honestly reflect what they measure)
    # Deprecated aliases — kept for one release, use _phrase_rate versions going forward
    fear_index: float = 0.0
    euphoria_index: float = 0.0
    activity_level: float = 0.0
    # New honest names
    explicit_fear_phrase_rate: float = 0.0
    explicit_euphoria_phrase_rate: float = 0.0
    warning_scam_phrase_rate: float = 0.0


class HistoryPoint(BaseModel):
    """A single point in time series data."""

    timestamp: str
    date: str  # Formatted date for display
    sentiment_score: float
    btc_price: Optional[float] = None
    fear_greed_index: Optional[int] = None
    # Deprecated aliases — kept for one release
    fear_index: float = 0.0
    euphoria_index: float = 0.0
    activity_level: float = 0.0
    # New honest names
    explicit_fear_phrase_rate: float = 0.0
    explicit_euphoria_phrase_rate: float = 0.0
    warning_scam_phrase_rate: float = 0.0


class DashboardHistory(BaseModel):
    """Historical time series data for charts."""

    days: int
    data: list[HistoryPoint]


class HistoryExplorerPoint(BaseModel):
    """One UTC calendar day in the long-range historical explorer."""

    date: str
    sentiment_score: Optional[float] = None
    adjusted_sentiment_score: Optional[float] = None
    btc_price: Optional[float] = None
    fear_greed_index: Optional[int] = None
    sample_count: int = 0
    legacy_sample_count: int = 0
    current_sample_count: int = 0


class SentimentModelAdjustment(BaseModel):
    """Frozen, experimental calibration metadata for the model cutover."""

    method: str
    experimental: bool = True
    cutover_at: str
    previous_model: str
    current_model: str
    active_model: Optional[str] = None
    slope: float
    intercept: float
    calibration_start: str
    calibration_end: str
    legacy_calibration_posts: int
    current_calibration_posts: int
    calibration_note: str
    description: str
    calibration_live_current_posts: int = 0


class HistoryExplorerResponse(BaseModel):
    """Daily historical series with explicit missing-day rows."""

    days: int
    start_date: str
    end_date: str
    model_adjustment: SentimentModelAdjustment
    data: list[HistoryExplorerPoint]


class SourceRanking(BaseModel):
    """Source accuracy ranking."""

    source: str
    weight: float
    accuracy: Optional[float] = None
    is_contrarian: bool = False
    sample_size: int = 0
    type_label: str = "Neutral"  # "Momentum", "Contrarian", "Neutral"


class PanicScoreComponent(BaseModel):
    """One additive component of the 24-hour Reddit panic score."""

    key: str
    label: str
    points: float
    max_points: int
    available: bool = True
    detail: str


class PanicScoreResponse(BaseModel):
    """24-hour Reddit panic score with its contributing inputs."""

    panic_score: float
    total_posts: int
    bearish_posts: int
    bullish_posts: int
    avg_sentiment: float
    sentiment_label: str
    window_hours: int = 24
    as_of: Optional[str] = None
    baseline_sentiment: Optional[float] = None
    fear_greed_index: Optional[int] = None
    fear_greed_as_of: Optional[str] = None
    components: list[PanicScoreComponent] = []
    panic_score_24h_ago: Optional[float] = None
    panic_score_24h_delta: Optional[float] = None
    previous_sentiment_label: Optional[str] = None
    formula_version: Optional[str] = None
    scoring_model: Optional[str] = None
    bearish_threshold: Optional[float] = None
    baseline_window_days: Optional[int] = None
    baseline_daily_posts: Optional[float] = None
    activity_ratio: Optional[float] = None
    sample_confidence: Optional[str] = None
    crowd_regime: Optional[str] = None
    crowd_regime_label: Optional[str] = None
    excluded_non_market_posts: int = 0


class SourceRankings(BaseModel):
    """All source rankings."""

    sources: list[SourceRanking]
    last_updated: Optional[str] = None


class AffiliateLink(BaseModel):
    """An affiliate link recommendation."""

    name: str
    description: str
    url: str
    category: str  # "exchange", "wallet", "tools", "tax"


class AffiliateResponse(BaseModel):
    """Contextual affiliate recommendations."""

    context: str  # "high_volatility", "general"
    recommendations: list[AffiliateLink]


class SourceBelief(BaseModel):
    """Bayesian belief for a single source."""

    source: str
    alpha: float
    beta: float
    accuracy: Optional[float] = None
    correlation: Optional[float] = None
    is_contrarian: bool = False
    total_crawls: int = 0
    last_updated: Optional[str] = None
    # Computed fields
    belief_mean: float  # alpha / (alpha + beta)
    belief_std: float  # Standard deviation of Beta distribution
    type_label: str = "Neutral"  # "Momentum", "Contrarian", "Neutral"


class BeliefsResponse(BaseModel):
    """All Bayesian beliefs from the model."""

    beliefs: list[SourceBelief]
    baseline_informativeness: float = 0.5
    total_crawls: int = 0
    last_belief_update: Optional[str] = None


class SourceSentimentPoint(BaseModel):
    """A single sentiment data point for a source."""

    timestamp: str
    date: str
    sentiment_score: float
    # Deprecated aliases — kept for one release
    fear_index: float = 0.0
    euphoria_index: float = 0.0
    activity_level: float = 0.0
    # New honest names
    explicit_fear_phrase_rate: float = 0.0
    explicit_euphoria_phrase_rate: float = 0.0
    warning_scam_phrase_rate: float = 0.0
    sample_size: int = 0


class SourceSentimentHistory(BaseModel):
    """Sentiment history for a specific source."""

    source: str
    days: int
    data: list[SourceSentimentPoint]


class AllSourcesHistory(BaseModel):
    """Sentiment history for all sources (for comparison charts)."""

    days: int
    sources: dict[str, list[SourceSentimentPoint]]


class RecentPost(BaseModel):
    """A recently crawled post."""

    id: int
    source: str
    title: str
    content: Optional[str] = None
    url: Optional[str] = None
    author: Optional[str] = None
    score: Optional[float] = None  # Sentiment score (-1 to 1)
    created_at: str
    crawled_at: str


class RecentPostsResponse(BaseModel):
    """Response containing recent posts."""

    posts: list[RecentPost]
    total: int
