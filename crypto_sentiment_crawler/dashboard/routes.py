"""Dashboard API routes."""

import json
import os
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Response

from ..config import settings
from ..portfolio_diagnostics import build_diagnostics
from .affiliates import get_affiliates_for_context
from .news_schemas import TrendingResponse
from .queries import (
    compute_beta_std,
    get_all_sources_sentiment_history,
    get_available_sources,
    get_daily_sentiment_counts,
    get_db_connection,
    get_fear_greed_history,
    get_history_explorer,
    get_latest_confounders,
    get_latest_price,
    get_latest_sentiment,
    get_price_change,
    get_price_history,
    get_published_weight_table,
    get_reddit_panic_score,
    get_sentiment_history,
    get_source_sentiment_history,
    get_source_similarity,
    get_source_weights,
    load_bayesian_beliefs,
    merge_history_data,
)
from .queries import (
    get_source_type_label as get_source_type_label_query,
)
from .schemas import (
    AffiliateLink,
    AffiliateResponse,
    AllSourcesHistory,
    BeliefsResponse,
    CoinPrice,
    DashboardHistory,
    DashboardSummary,
    HistoryExplorerResponse,
    HistoryPoint,
    PanicScoreResponse,
    RecentPost,
    RecentPostsResponse,
    SourceBelief,
    SourceRanking,
    SourceRankings,
    SourceSentimentHistory,
    SourceSentimentPoint,
)

router = APIRouter(prefix="/api", tags=["dashboard"])

# These handlers intentionally use ``def`` rather than ``async def``. FastAPI
# runs them in its thread pool so synchronous sqlite3 queries cannot block the
# server event loop while waiting on another writer.

DB_PATH = os.environ.get("DB_PATH", "data/sentiment.db")
STATE_PATH = os.environ.get("STATE_PATH", "data/orchestrator_state.json")
TRENDING_PATH = os.environ.get(
    "TRENDING_PATH",
    os.path.join(os.path.dirname(DB_PATH), "trending_today.json"),
)

_HISTORY_EXPLORER_CACHE_TTL_SECONDS = 60.0
_HISTORY_EXPLORER_CACHE_MAX_ENTRIES = 32
_HISTORY_EXPLORER_CACHE_LOCK = threading.Lock()
_history_explorer_cache: dict[tuple[str, int, str], tuple[float, dict]] = {}


@router.get("/portfolio/forward")
def get_forward_portfolio():
    """Expose published forward-paper records without opening a writable DB."""
    response = {
        "status": "unavailable",
        "source": "forward_paper",
        "research_status": "paper_only",
        "disclaimer": "Forward paper results only; not investment advice. No records exist until real publication.",
        "summary": {"decisions": 0, "pending": 0, "unavailable": 0, "realized": 0},
        "decisions": [],
    }
    path = os.environ.get("PANICRADAR_FORWARD_LEDGER_PATH")
    if not path or not Path(path).is_file():
        return response
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute("SELECT * FROM published_decisions ORDER BY rowid").fetchall()
            decisions = []
            for row in rows:
                item = dict(row)
                item.pop("decision_json", None)
                for column, key in (
                    ("weights_json", "weights"),
                    ("benchmark_json", "benchmark"),
                    ("previous_weights_json", "previous_weights"),
                ):
                    item[key] = json.loads(item.pop(column))
                events = conn.execute(
                    "SELECT * FROM outcome_events WHERE decision_id=? ORDER BY rowid",
                    (item["decision_id"],),
                ).fetchall()
                item["outcomes"] = []
                for event in events:
                    outcome = dict(event)
                    outcome["payload"] = json.loads(outcome.pop("payload_json"))
                    item["outcomes"].append(outcome)
                item["status"] = item["outcomes"][-1]["status"] if item["outcomes"] else "pending"
                item["current_outcome"] = (
                    item["outcomes"][-1]["payload"] if item["outcomes"] else None
                )
                decisions.append(item)
            counts = {
                name: sum(d["status"] == name for d in decisions)
                for name in ("pending", "unavailable", "realized")
            }
            response.update(
                status="empty" if not decisions else "available",
                summary={"decisions": len(decisions), **counts},
                decisions=decisions,
            )
        finally:
            conn.close()
    except (sqlite3.Error, ValueError, TypeError, KeyError):
        # Keep storage details and paths out of the public response.
        return response
    return response


@router.get("/portfolio/weekly-diagnostics")
def get_weekly_diagnostics():
    """Expose the latest private weekly M2 diagnostics without writing the store."""
    response = {
        "status": "unavailable",
        "source": "weekly_inference",
        "research_status": "paper_only",
        "disclaimer": (
            "Weekly private paper inference only; not a live signal, investment advice, "
            "or a historical replay result."
        ),
        "diagnostics": None,
    }
    path = os.environ.get("PANICRADAR_M2_STORE_PATH")
    if not path or not Path(path).is_file():
        return response
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            row = conn.execute(
                "SELECT body FROM current_snapshot JOIN snapshots USING(run_id) "
                "WHERE singleton=1"
            ).fetchone()
            if not row:
                return response
            snapshot = json.loads(row[0])
            latest = conn.execute(
                "SELECT status FROM run_events ORDER BY cutoff DESC, id DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        diagnostics = build_diagnostics(snapshot, "weekly-inference")
        asof = datetime.fromisoformat(snapshot["decision_date"]).date()
        now_date = datetime.now(timezone.utc).date()
        stale_by_age = (now_date - asof).days > 9
        stale_by_failure = latest is not None and latest[0] == "failed"
        if stale_by_age or stale_by_failure:
            response.update(
                status="stale",
                stale_reason=(
                    "latest weekly run failed" if stale_by_failure else "weekly snapshot is stale"
                ),
            )
        else:
            response.update(status="available")
        response.update(
            run_id=snapshot.get("run_id"),
            model_version=snapshot.get("model_version"),
            diagnostics=diagnostics,
        )
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        # Keep storage details and paths out of the public response.
        return {
            "status": "unavailable",
            "source": "weekly_inference",
            "research_status": "paper_only",
            "disclaimer": response["disclaimer"],
            "diagnostics": None,
        }
    return response


def get_sentiment_state(score: float) -> str:
    """Convert sentiment score to human-readable state."""
    if score > 0.2:
        return "Bullish"
    elif score < -0.2:
        return "Bearish"
    return "Neutral"


def get_fear_greed_label(index: int | None) -> str:
    """Convert fear & greed index to human-readable label."""
    if index is None:
        return "Unknown"
    if index <= 20:
        return "Extreme Fear"
    elif index <= 40:
        return "Fear"
    elif index <= 60:
        return "Neutral"
    elif index <= 80:
        return "Greed"
    return "Extreme Greed"


def get_volatility_state(volatility: float | None) -> str:
    """Convert volatility percentage to human-readable state."""
    if volatility is None:
        return "Unknown"
    if volatility < 2:
        return "Low"
    elif volatility < 4:
        return "Moderate"
    elif volatility < 6:
        return "High"
    return "Extreme"


def get_source_type_label(accuracy: float | None, is_contrarian: bool) -> str:
    """Get source type label based on accuracy and contrarian status."""
    if is_contrarian:
        return "Contrarian"
    if accuracy is not None and accuracy > 0.5:
        return "Momentum"
    return "Neutral"


def _latest_data_timestamp(*timestamps: object) -> str | None:
    """Return the newest parseable source timestamp, normalized to ISO-8601."""
    latest: datetime | None = None
    for value in timestamps:
        if not value:
            continue
        if isinstance(value, datetime):
            parsed = value
        else:
            try:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        if latest is None or parsed > latest:
            latest = parsed
    return latest.isoformat() if latest else None


@router.get("/dashboard/summary", response_model=DashboardSummary)
def get_dashboard_summary():
    """
    Get current dashboard summary metrics.

    Returns current sentiment score, fear & greed index, volatility,
    and multi-dimensional crowd psychology indicators.
    """
    conn = get_db_connection(DB_PATH)
    try:
        # Get latest data from each source
        sentiment = get_latest_sentiment(conn)
        confounders = get_latest_confounders(conn)
        price = get_latest_price(conn, "BTC")
        change_24h = get_price_change(conn, "BTC", 24)
        change_7d = get_price_change(conn, "BTC", 168)  # 7 * 24 hours

        sentiment_score = sentiment["sentiment_score"]
        fear_greed = confounders["fear_greed_index"]
        volatility = confounders["volatility_24h"]

        sentiment_as_of = sentiment.get("timestamp")
        market_as_of = confounders.get("timestamp")
        price_as_of = price.get("timestamp")

        return DashboardSummary(
            timestamp=datetime.now(timezone.utc).isoformat(),
            as_of=_latest_data_timestamp(
                sentiment_as_of, market_as_of, price_as_of
            ),
            sentiment_as_of=sentiment_as_of,
            market_as_of=market_as_of,
            price_as_of=price_as_of,
            sentiment_score=round(sentiment_score, 3),
            sentiment_state=get_sentiment_state(sentiment_score),
            fear_greed_index=fear_greed,
            fear_greed_label=get_fear_greed_label(fear_greed),
            volatility_24h=volatility,
            volatility_state=get_volatility_state(volatility),
            btc_price=price["price"],
            btc_change_24h=round(change_24h, 2) if change_24h else None,
            btc_change_7d=round(change_7d, 2) if change_7d else None,
            # Deprecated — remove in next release
            fear_index=round(sentiment["fear_index"], 3),
            euphoria_index=round(sentiment["euphoria_index"], 3),
            activity_level=round(sentiment["activity_level"], 3),
            # New honest names
            explicit_fear_phrase_rate=round(sentiment["fear_index"], 3),
            explicit_euphoria_phrase_rate=round(sentiment["euphoria_index"], 3),
            warning_scam_phrase_rate=round(sentiment["activity_level"], 3),
        )
    finally:
        conn.close()


@router.get("/dashboard/history", response_model=DashboardHistory)
def get_dashboard_history(
    days: int = Query(30, ge=1, le=90, description="Number of days of history"),
):
    """
    Get historical time series data for charts.

    Returns daily sentiment scores, BTC prices, and fear & greed index
    for the specified number of days.
    """
    conn = get_db_connection(DB_PATH)
    try:
        sentiment = get_sentiment_history(conn, days)
        prices = get_price_history(conn, "BTC", days)
        fear_greed = get_fear_greed_history(conn, days)

        merged = merge_history_data(sentiment, prices, fear_greed)

        history_points = [
            HistoryPoint(
                timestamp=point["timestamp"],
                date=point["date"],
                sentiment_score=round(point["sentiment_score"], 3),
                btc_price=point["btc_price"],
                fear_greed_index=point["fear_greed_index"],
                # Deprecated — remove in next release
                fear_index=round(point.get("fear_index", 0), 4),
                euphoria_index=round(point.get("euphoria_index", 0), 4),
                activity_level=round(point.get("activity_level", 0), 4),
                # New honest names
                explicit_fear_phrase_rate=round(point.get("fear_index", 0), 4),
                explicit_euphoria_phrase_rate=round(point.get("euphoria_index", 0), 4),
                warning_scam_phrase_rate=round(point.get("activity_level", 0), 4),
            )
            for point in merged
        ]

        return DashboardHistory(days=days, data=history_points)
    finally:
        conn.close()


@router.get("/dashboard/history/explorer", response_model=HistoryExplorerResponse)
def get_dashboard_history_explorer(
    days: int = Query(
        365,
        ge=1,
        le=730,
        description="Number of UTC calendar days to include (up to 2 years)",
    ),
):
    """Get daily sentiment, BTC price, and Fear & Greed over a longer window.

    Missing days are returned explicitly with null values so clients can show
    gaps and report real coverage instead of treating absence as zero.
    """
    today_utc = datetime.now(timezone.utc).date().isoformat()
    cache_key = (DB_PATH, days, today_utc)
    now = time.monotonic()
    with _HISTORY_EXPLORER_CACHE_LOCK:
        cached = _history_explorer_cache.get(cache_key)
        if cached and now - cached[0] < _HISTORY_EXPLORER_CACHE_TTL_SECONDS:
            return cached[1]

    conn = get_db_connection(DB_PATH)
    try:
        result = get_history_explorer(conn, days)
    finally:
        conn.close()

    with _HISTORY_EXPLORER_CACHE_LOCK:
        if len(_history_explorer_cache) >= _HISTORY_EXPLORER_CACHE_MAX_ENTRIES:
            cutoff = time.monotonic() - _HISTORY_EXPLORER_CACHE_TTL_SECONDS
            expired = [k for k, (ts, _) in _history_explorer_cache.items() if ts < cutoff]
            for k in expired:
                _history_explorer_cache.pop(k, None)
            if len(_history_explorer_cache) >= _HISTORY_EXPLORER_CACHE_MAX_ENTRIES:
                _history_explorer_cache.clear()
        _history_explorer_cache[cache_key] = (time.monotonic(), result)

    return result


@router.get("/dashboard/sources", response_model=SourceRankings)
def get_source_rankings():
    """
    Get source accuracy rankings.

    Returns sources ranked by their predictive weight, including
    accuracy, contrarian status, and sample size.
    """
    conn = get_db_connection(DB_PATH)
    try:
        result = get_source_weights(conn)

        rankings = [
            SourceRanking(
                source=s["source"],
                weight=round(s["weight"], 4),
                accuracy=round(s["accuracy"], 3) if s["accuracy"] else None,
                is_contrarian=s["is_contrarian"],
                sample_size=s["sample_size"],
                type_label=get_source_type_label(s["accuracy"], s["is_contrarian"]),
            )
            for s in result["sources"]
        ]

        return SourceRankings(
            sources=rankings,
            last_updated=result["last_updated"],
        )
    finally:
        conn.close()


@router.get("/affiliates", response_model=AffiliateResponse)
def get_affiliates():
    """
    Get contextual affiliate recommendations.

    Returns affiliate links appropriate for the current market volatility.
    High volatility shows trading/security partners, low volatility shows
    general tools and services.
    """
    conn = get_db_connection(DB_PATH)
    try:
        confounders = get_latest_confounders(conn)
        volatility_state = get_volatility_state(confounders["volatility_24h"])

        context, affiliates = get_affiliates_for_context(volatility_state)

        return AffiliateResponse(
            context=context,
            recommendations=[AffiliateLink(**a) for a in affiliates],
        )
    finally:
        conn.close()


@router.get("/dashboard/beliefs", response_model=BeliefsResponse)
def get_bayesian_beliefs():
    """
    Get current Bayesian beliefs from the model.

    Returns all source beliefs with alpha/beta parameters, accuracy,
    correlation, and contrarian status. Beliefs are updated daily
    based on observed prediction accuracy.
    """
    state = load_bayesian_beliefs(STATE_PATH)

    # Load accuracy data from the published weight snapshot and per-source crawl counts.
    conn = get_db_connection(DB_PATH)
    try:
        cursor = conn.cursor()
        weight_table = get_published_weight_table(conn)
        if weight_table == "active_source_weights":
            cursor.execute("SELECT belief_version FROM belief_publications WHERE id = 1")
            publication = cursor.fetchone()
            published_version = publication["belief_version"] if publication else None
        else:
            published_version = state.get("belief_version")

        if published_version == state.get("belief_version"):
            cursor.execute(
                f"SELECT source, accuracy, is_contrarian FROM {weight_table}"
            )
            source_weights = {
                row["source"]: {
                    "accuracy": row["accuracy"],
                    "is_contrarian": bool(row["is_contrarian"]),
                }
                for row in cursor.fetchall()
            }
        else:
            source_weights = {}

        # Get per-source crawl counts from sentiment_raw (has source column)
        cursor.execute(
            "SELECT source, COUNT(*) as count FROM sentiment_raw GROUP BY source"
        )
        source_crawl_counts = {row["source"]: row["count"] for row in cursor.fetchall()}

        # Get global total from sentiment_raw
        cursor.execute("SELECT COUNT(*) FROM sentiment_raw")
        db_total_crawls = cursor.fetchone()[0]
    finally:
        conn.close()

    beliefs = []
    for source, belief in state.get("beliefs", {}).items():
        alpha = belief.get("alpha", 1.0)
        beta = belief.get("beta", 1.0)
        # Get accuracy from source_weights table, fallback to belief
        sw = source_weights.get(source, {})
        accuracy = sw.get("accuracy") or belief.get("accuracy")
        is_contrarian = sw.get("is_contrarian", belief.get("is_contrarian", False))
        # Get per-source count from database, fallback to state file
        total_crawls = source_crawl_counts.get(source, belief.get("total_crawls", 0))

        beliefs.append(
            SourceBelief(
                source=source,
                alpha=round(alpha, 2),
                beta=round(beta, 2),
                accuracy=round(accuracy, 4) if accuracy is not None else None,
                correlation=round(belief.get("correlation", 0), 4)
                if belief.get("correlation") is not None
                else None,
                is_contrarian=is_contrarian,
                total_crawls=total_crawls,
                last_updated=belief.get("last_updated"),
                belief_mean=round(alpha / (alpha + beta), 4) if (alpha + beta) > 0 else 0.5,
                belief_std=round(compute_beta_std(alpha, beta), 4),
                type_label=get_source_type_label_query(accuracy, is_contrarian),
            )
        )

    # Sort by total_crawls descending (most active sources first)
    beliefs.sort(key=lambda b: b.total_crawls, reverse=True)

    return BeliefsResponse(
        beliefs=beliefs,
        baseline_informativeness=state.get("baseline_informativeness", 0.5),
        total_crawls=db_total_crawls,
        last_belief_update=state.get("last_belief_update"),
    )


@router.get("/dashboard/beliefs/similarity")
def get_beliefs_similarity():
    """
    Get source similarity data computed from GP feature vectors.

    Returns pairwise feature distances, nearest neighbors, and a heatmap
    matrix for visualizing which sources behave most similarly.
    """
    conn = get_db_connection(DB_PATH)
    try:
        return get_source_similarity(conn, STATE_PATH)
    finally:
        conn.close()


@router.get("/dashboard/sources/{source}/history", response_model=SourceSentimentHistory)
def get_source_history(
    source: str,
    days: int = Query(30, ge=1, le=90, description="Number of days of history"),
):
    """
    Get sentiment history for a specific source/subreddit.

    Returns daily sentiment scores and sample sizes for the specified
    source over the given time period.
    """
    conn = get_db_connection(DB_PATH)
    try:
        history = get_source_sentiment_history(conn, source, days)

        return SourceSentimentHistory(
            source=source,
            days=days,
            data=[
                SourceSentimentPoint(
                    timestamp=point["timestamp"],
                    date=point["date"],
                    sentiment_score=round(point["sentiment_score"], 3),
                    # Deprecated — remove in next release
                    fear_index=round(point.get("fear_index", 0), 4),
                    euphoria_index=round(point.get("euphoria_index", 0), 4),
                    activity_level=round(point.get("activity_level", 0), 4),
                    # New honest names
                    explicit_fear_phrase_rate=round(point.get("fear_index", 0), 4),
                    explicit_euphoria_phrase_rate=round(point.get("euphoria_index", 0), 4),
                    warning_scam_phrase_rate=round(point.get("activity_level", 0), 4),
                    sample_size=point["sample_size"],
                )
                for point in history
            ],
        )
    finally:
        conn.close()


@router.get("/dashboard/sources/history/all", response_model=AllSourcesHistory)
def get_all_sources_history(
    days: int = Query(30, ge=1, le=90, description="Number of days of history"),
):
    """
    Get sentiment history for all active sources.

    Returns daily sentiment data for all sources with sufficient data,
    useful for comparison charts.
    """
    conn = get_db_connection(DB_PATH)
    try:
        all_history = get_all_sources_sentiment_history(conn, days)

        formatted = {}
        for source, history in all_history.items():
            formatted[source] = [
                SourceSentimentPoint(
                    timestamp=point["timestamp"],
                    date=point["date"],
                    sentiment_score=round(point["sentiment_score"], 3),
                    # Deprecated — remove in next release
                    fear_index=round(point.get("fear_index", 0), 4),
                    euphoria_index=round(point.get("euphoria_index", 0), 4),
                    activity_level=round(point.get("activity_level", 0), 4),
                    # New honest names
                    explicit_fear_phrase_rate=round(point.get("fear_index", 0), 4),
                    explicit_euphoria_phrase_rate=round(point.get("euphoria_index", 0), 4),
                    warning_scam_phrase_rate=round(point.get("activity_level", 0), 4),
                    sample_size=point["sample_size"],
                )
                for point in history
            ]

        return AllSourcesHistory(days=days, sources=formatted)
    finally:
        conn.close()


@router.get("/dashboard/sources/list")
def get_sources_list():
    """
    Get list of all available sources with sentiment data.

    Returns source names that can be used with the source history endpoint.
    """
    conn = get_db_connection(DB_PATH)
    try:
        sources = get_available_sources(conn)
        return {"sources": sources, "count": len(sources)}
    finally:
        conn.close()


# Stablecoin symbols excluded from coin pickers
STABLECOINS = {
    "USDT", "USDC", "DAI", "BUSD", "FRAX", "TUSD", "USDP",
    "PYUSD", "FDUSD", "USDe", "crvUSD", "USTC",
}


@router.get("/dashboard/coins")
def get_coins_list():
    """
    Get tracked coins sorted by latest market cap (descending).
    Stablecoins are excluded. Guarantees at least 6 coins by
    supplementing with the configured coins list when the DB
    hasn't populated price data for all tracked coins yet.
    """
    conn = get_db_connection(DB_PATH)
    try:
        # Rank by latest market cap (DB-driven)
        cursor = conn.execute(
            """
            SELECT DISTINCT pd1.coin
            FROM price_data pd1
            WHERE pd1.timestamp = (
                SELECT MAX(pd2.timestamp)
                FROM price_data pd2
                WHERE pd2.coin = pd1.coin
            )
              AND pd1.market_cap IS NOT NULL
            ORDER BY pd1.market_cap DESC
            """
        )
        ranked = [row["coin"] for row in cursor.fetchall()
                  if row["coin"].upper() not in STABLECOINS]

        # Supplement from configured list so the frontend always
        # has enough slots even before the collector has run
        min_coins = 6
        cfg_coins = [c for c in settings.coins_list
                     if c.upper() not in STABLECOINS
                     and c not in ranked]
        coins = ranked + cfg_coins

        if not coins:
            # Absolute fallback — no DB data at all
            coins = [c for c in settings.coins_list
                     if c.upper() not in STABLECOINS]

        return {"coins": coins[:min_coins], "count": len(coins[:min_coins])}
    finally:
        conn.close()


@router.get("/dashboard/coins/{coin}", response_model=CoinPrice)
def get_coin_price(coin: str):
    """
    Get price data for a specific coin including 24h, 7d, and 30d changes.
    """
    conn = get_db_connection(DB_PATH)
    try:
        price = get_latest_price(conn, coin.upper())
        change_24h = get_price_change(conn, coin.upper(), 24)
        change_7d = get_price_change(conn, coin.upper(), 168)  # 7 * 24
        change_30d = get_price_change(conn, coin.upper(), 720)  # 30 * 24

        return CoinPrice(
            coin=coin.upper(),
            price=price["price"],
            change_24h=round(change_24h, 2) if change_24h else None,
            change_7d=round(change_7d, 2) if change_7d else None,
            change_30d=round(change_30d, 2) if change_30d else None,
        )
    finally:
        conn.close()


@router.get("/dashboard/coins/{coin}/history")
def get_coin_price_history(
    coin: str,
    days: int = Query(30, ge=1, le=90, description="Number of days of history"),
):
    """
    Get price history for a specific coin.
    """
    conn = get_db_connection(DB_PATH)
    try:
        prices = get_price_history(conn, coin.upper(), days)
        return {
            "coin": coin.upper(),
            "days": days,
            "data": [
                {
                    "date": p["date"],
                    "timestamp": f"{p['date']}T00:00:00Z",
                    "price": p["price"],
                }
                for p in prices
            ],
        }
    finally:
        conn.close()


@router.get("/dashboard/posts/recent", response_model=RecentPostsResponse)
def get_recent_posts(
    limit: int = Query(20, ge=1, le=100, description="Number of posts to return"),
    source: str | None = Query(None, description="Filter by source"),
):
    """
    Get recently crawled posts.

    Returns the most recent posts from the sentiment_raw table,
    optionally filtered by source.
    """
    import json

    conn = get_db_connection(DB_PATH)
    try:
        if source:
            cursor = conn.execute(
                """
                SELECT sr.id, sr.source, sr.raw_data, sr.timestamp, sr.created_at, uss.final_score
                FROM sentiment_raw sr
                LEFT JOIN user_sentiment_scores uss ON sr.id = uss.raw_id
                WHERE sr.source = ?
                ORDER BY sr.timestamp DESC
                LIMIT ?
                """,
                (source, limit),
            )
        else:
            cursor = conn.execute(
                """
                SELECT sr.id, sr.source, sr.raw_data, sr.timestamp, sr.created_at, uss.final_score
                FROM sentiment_raw sr
                LEFT JOIN user_sentiment_scores uss ON sr.id = uss.raw_id
                ORDER BY sr.timestamp DESC
                LIMIT ?
                """,
                (limit,),
            )

        posts = []
        for row in cursor.fetchall():
            try:
                data = json.loads(row["raw_data"])
                posts.append(
                    RecentPost(
                        id=row["id"],
                        source=row["source"],
                        title=data.get("title", data.get("text", "")[:100]),
                        content=data.get("text") or data.get("selftext") or data.get("body"),
                        url=data.get("url") or data.get("permalink"),
                        author=data.get("author"),
                        score=row["final_score"],
                        created_at=row["timestamp"],
                        crawled_at=row["created_at"],
                    )
                )
            except (json.JSONDecodeError, KeyError):
                continue

        # Get total count
        if source:
            count_cursor = conn.execute(
                "SELECT COUNT(*) FROM sentiment_raw WHERE source = ?", (source,)
            )
        else:
            count_cursor = conn.execute("SELECT COUNT(*) FROM sentiment_raw")
        total = count_cursor.fetchone()[0]

        return RecentPostsResponse(posts=posts, total=total)
    finally:
        conn.close()


@router.get("/dashboard/sentiment/daily")
def get_daily_sentiment(
    days: int = Query(30, ge=1, le=90, description="Number of days of history"),
    source: str | None = Query(None, description="Filter by source"),
):
    """
    Get daily sentiment counts for bull/bear visualization.

    Returns daily counts of bullish, bearish, mixed, and neutral posts.
    Useful for diverging bar charts showing sentiment distribution.
    """
    conn = get_db_connection(DB_PATH)
    try:
        data = get_daily_sentiment_counts(conn, days, source)
        return {
            "days": days,
            "source": source,
            "data": data,
        }
    finally:
        conn.close()


@router.get("/dashboard/panic-score", response_model=PanicScoreResponse)
def get_panic_score():
    """
    Get Reddit-based panic score for the last 24 hours.

    Returns a panic score (0-100) calculated from Reddit post sentiment,
    along with supporting metrics like fear post count and overall sentiment.
    """
    conn = get_db_connection(DB_PATH)
    try:
        return get_reddit_panic_score(conn)
    finally:
        conn.close()


@router.get("/ops/health")
def get_ops_health():
    """
    Pipeline health monitoring endpoint.

    Checks freshness of price data, sentiment scores, belief updates,
    and active data sources. Returns a composite health status.
    """
    from ..logging_config import logger as ops_logger

    conn = get_db_connection(DB_PATH)
    now = datetime.now(timezone.utc)

    checks = {}
    overall_status = "healthy"

    # --- Price freshness ---
    try:
        cursor = conn.execute(
            "SELECT MAX(timestamp) as ts FROM price_data WHERE coin = 'BTC'"
        )
        row = cursor.fetchone()
        if row and row["ts"]:
            ts = datetime.fromisoformat(row["ts"])
            # Handle both tz-aware and naive
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            age = (now - ts).total_seconds()
            if age > 1800:  # 30 min → critical
                checks["price_freshness"] = {"status": "critical", "age_seconds": round(age), "max_age": 1800}
                overall_status = "unhealthy"
            elif age > 600:  # 10 min → warn
                checks["price_freshness"] = {"status": "degraded", "age_seconds": round(age), "max_age": 600}
                if overall_status != "unhealthy":
                    overall_status = "degraded"
            else:
                checks["price_freshness"] = {"status": "ok", "age_seconds": round(age), "max_age": 600}
        else:
            checks["price_freshness"] = {"status": "critical", "age_seconds": None, "max_age": 600}
            overall_status = "unhealthy"
    except Exception:
        ops_logger.exception("Price freshness health check failed")
        checks["price_freshness"] = {
            "status": "error",
            "message": "Unable to check price freshness",
        }
        overall_status = "unhealthy"

    # --- Sentiment freshness ---
    # Prefer row ingestion time (`created_at`) over Reddit post publication time
    # (`timestamp`) so threads that take >1h to cross the comment threshold do
    # not look like a stalled crawler. Thresholds reflect real bear-market and
    # overnight Reddit cadence (3h warn, 12h critical).
    sentiment_warn_age = 10800  # 3 hr -> degraded
    sentiment_crit_age = 43200  # 12 hr -> critical
    try:
        uss_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(user_sentiment_scores)").fetchall()
        }
        has_uss_created_at = "created_at" in uss_cols
        uss_fresh_expr = (
            "MAX(datetime(COALESCE(created_at, timestamp)))"
            if has_uss_created_at
            else "MAX(datetime(timestamp))"
        )
        cursor = conn.execute(
            f"SELECT {uss_fresh_expr} as ts FROM user_sentiment_scores"
        )
        row = cursor.fetchone()
        if row and row["ts"]:
            ts = datetime.fromisoformat(row["ts"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            age = max(0.0, (now - ts).total_seconds())
            if age > sentiment_crit_age:  # 12 hr → critical
                checks["sentiment_freshness"] = {
                    "status": "critical",
                    "age_seconds": round(age),
                    "max_age": sentiment_crit_age,
                }
                overall_status = "unhealthy"
            elif age > sentiment_warn_age:  # 3 hr → warn
                checks["sentiment_freshness"] = {
                    "status": "degraded",
                    "age_seconds": round(age),
                    "max_age": sentiment_warn_age,
                }
                if overall_status != "unhealthy":
                    overall_status = "degraded"
            else:
                checks["sentiment_freshness"] = {
                    "status": "ok",
                    "age_seconds": round(age),
                    "max_age": sentiment_warn_age,
                }
        else:
            checks["sentiment_freshness"] = {
                "status": "critical",
                "age_seconds": None,
                "max_age": sentiment_warn_age,
            }
            overall_status = "unhealthy"
    except Exception:
        ops_logger.exception("Sentiment freshness health check failed")
        checks["sentiment_freshness"] = {
            "status": "error",
            "message": "Unable to check sentiment freshness",
        }
        overall_status = "unhealthy"

    # --- Reddit sentiment freshness (drives the 24h panic score) ---
    try:
        uss_reddit_fresh_expr = (
            "MAX(datetime(COALESCE(uss.created_at, uss.timestamp)))"
            if has_uss_created_at
            else "MAX(datetime(uss.timestamp))"
        )
        cursor = conn.execute(
            f"SELECT {uss_reddit_fresh_expr} as ts "
            "FROM user_sentiment_scores uss "
            "JOIN sentiment_raw sr ON uss.raw_id = sr.id "
            "WHERE sr.source LIKE 'reddit_%' "
            "AND uss.final_score IS NOT NULL"
        )
        row = cursor.fetchone()
        if row and row["ts"]:
            ts = datetime.fromisoformat(row["ts"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            age = max(0.0, (now - ts).total_seconds())
            if age > sentiment_crit_age:  # 12 hr → critical
                checks["reddit_sentiment_freshness"] = {
                    "status": "critical",
                    "age_seconds": round(age),
                    "max_age": sentiment_crit_age,
                }
                overall_status = "unhealthy"
            elif age > sentiment_warn_age:  # 3 hr → warn
                checks["reddit_sentiment_freshness"] = {
                    "status": "degraded",
                    "age_seconds": round(age),
                    "max_age": sentiment_warn_age,
                }
                if overall_status != "unhealthy":
                    overall_status = "degraded"
            else:
                checks["reddit_sentiment_freshness"] = {
                    "status": "ok",
                    "age_seconds": round(age),
                    "max_age": sentiment_warn_age,
                }
        else:
            checks["reddit_sentiment_freshness"] = {
                "status": "critical",
                "age_seconds": None,
                "max_age": sentiment_warn_age,
            }
            overall_status = "unhealthy"
    except Exception:
        ops_logger.exception("Reddit sentiment freshness health check failed")
        checks["reddit_sentiment_freshness"] = {
            "status": "error",
            "message": "Unable to check Reddit sentiment freshness",
        }
        overall_status = "unhealthy"

    # --- Belief update freshness ---
    try:
        state_path = Path(STATE_PATH)
        if state_path.exists():
            state = json.loads(state_path.read_text())
            last_update = state.get("last_belief_update")
            if last_update:
                ts = datetime.fromisoformat(last_update)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                age = (now - ts).total_seconds()
                if age > 7200:  # 2 hr → critical
                    checks["belief_update"] = {"status": "critical", "age_seconds": round(age), "max_age": 7200}
                    overall_status = "unhealthy"
                elif age > 2700:  # 45 min → warn
                    checks["belief_update"] = {"status": "degraded", "age_seconds": round(age), "max_age": 2700}
                    if overall_status != "unhealthy":
                        overall_status = "degraded"
                else:
                    checks["belief_update"] = {"status": "ok", "age_seconds": round(age), "max_age": 2700}
            else:
                checks["belief_update"] = {"status": "unknown", "age_seconds": None, "max_age": 2700}
                if overall_status != "unhealthy":
                    overall_status = "degraded"
        else:
            checks["belief_update"] = {"status": "unknown", "age_seconds": None, "max_age": 2700}
            if overall_status != "unhealthy":
                overall_status = "degraded"
    except Exception:
        ops_logger.exception("Belief update health check failed")
        checks["belief_update"] = {
            "status": "error",
            "message": "Unable to check belief updates",
        }
        overall_status = "unhealthy"

    # --- Active sources ---
    try:
        cutoff = (now - timedelta(hours=24)).isoformat()
        cursor = conn.execute(
            "SELECT COUNT(DISTINCT source) as count "
            "FROM sentiment_raw WHERE timestamp >= ?",
            (cutoff,),
        )
        row = cursor.fetchone()
        count = row["count"] if row else 0
        if count == 0:
            checks["active_sources"] = {"status": "degraded", "count": 0, "min": 1}
            if overall_status != "unhealthy":
                overall_status = "degraded"
        else:
            checks["active_sources"] = {"status": "ok", "count": count, "min": 1}
    except Exception:
        ops_logger.exception("Active sources health check failed")
        checks["active_sources"] = {
            "status": "error",
            "message": "Unable to check active sources",
        }
        overall_status = "unhealthy"

    conn.close()

    # Log degraded/unhealthy
    if overall_status != "healthy":
        ops_logger.warning(
            "Health check: %s — %s",
            overall_status,
            {
                k: v.get("status") for k, v in checks.items()
            },
        )

    result = {
        "status": overall_status,
        "timestamp": now.isoformat(),
        "checks": checks,
    }

    if overall_status == "unhealthy":
        raise HTTPException(status_code=503, detail=result)

    return result


@router.get("/news/trending", response_model=TrendingResponse)
def get_trending_signals():
    """
    Get today's trending signals and market intelligence.

    Returns trending topics, signals, coins, and market context
    extracted daily from Reddit, CoinGecko, and X.
    """
    trending_file = Path(TRENDING_PATH)
    if not trending_file.exists():
        raise HTTPException(
            status_code=404,
            detail="No trending data available. Check back after 7:45 AM CT.",
        )

    try:
        data = json.loads(trending_file.read_text())
    except json.JSONDecodeError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to parse trending data: {e}",
        )

    try:
        return TrendingResponse(**data)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Trending data validation failed: {e}",
        )


def _format_rss_datetime(raw: str | None) -> str:
    """Format an ISO timestamp or YYYY-MM-DD date string into RFC 2822 UTC."""
    if raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return format_datetime(dt.astimezone(timezone.utc), usegmt=True)
        except ValueError:
            pass
    return format_datetime(datetime.now(timezone.utc), usegmt=True)


@router.get("/news/rss")
def get_trending_rss():
    """Return today's intelligence briefing as an RSS 2.0 XML feed."""
    trending = get_trending_signals()

    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "PanicRadar Daily Crypto Intelligence Briefing"
    ET.SubElement(channel, "link").text = "https://panicradar.ai/news"
    ET.SubElement(channel, "description").text = (
        trending.summary
        or "Daily crypto crowd-risk intelligence briefing from PanicRadar.ai."
    )
    ET.SubElement(channel, "language").text = "en-us"
    pub_rfc2822 = _format_rss_datetime(trending.generated_at or trending.date)
    ET.SubElement(channel, "lastBuildDate").text = pub_rfc2822

    for idx, signal in enumerate(trending.signals):
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = signal.headline
        raw_url = getattr(signal, "url", None) or getattr(signal, "source_url", None) or ""
        link = (
            raw_url
            if isinstance(raw_url, str) and raw_url.startswith(("http://", "https://"))
            else "https://panicradar.ai/news"
        )
        ET.SubElement(item, "link").text = link
        guid = ET.SubElement(item, "guid", isPermaLink="false")
        guid.text = f"panicradar-news-{trending.date}-{idx}"
        ET.SubElement(item, "pubDate").text = _format_rss_datetime(
            getattr(signal, "timestamp", None) or trending.generated_at or trending.date
        )
        summary_part = getattr(signal, "summary", None)
        parts = [p for p in (summary_part, signal.why_interesting) if p]
        if signal.source:
            parts.append(f"Source: {signal.source}")
        ET.SubElement(item, "description").text = " — ".join(parts)

    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    return Response(content=xml_bytes, media_type="application/rss+xml; charset=utf-8")
