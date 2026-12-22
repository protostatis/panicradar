"""Database queries for dashboard data."""

import json
import math
import sqlite3
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from ..model_provenance import CURRENT_SENTIMENT_MODEL, PREVIOUS_SENTIMENT_MODEL
from ..source_taxonomy import sql_market_reddit_filter
from ..sqlite_utils import connect_sqlite, iso_cutoff_sql

# SQLite date modifiers for iso_cutoff_sql(). Kept as named constants so the
# query f-strings never reuse the string's own quote character inside an
# expression (Python 3.11 compatibility) and the modifier text is defined once.
_MOD_DAYS = "'-' || ? || ' days'"
_MOD_24H = "'-24 hours'"
_MOD_30D = "'-30 days'"
_MOD_8D = "'-8 days'"
_MOD_61D = "'-61 days'"

PANIC_SCORE_FORMULA_VERSION = "v2_qwen3_market"
PANIC_SCORE_FORMULA_VERSION_JEV = "v3_jev_market"
PANIC_SCORE_FORMULA_VERSION_LLM = "v2_llm_market"
LEGACY_PANIC_FORMULA_VERSION = "v1_legacy"

_PANIC_PROFILE_LEGACY_MINILM = {
    "name": "legacy_minilm",
    "formula_version": PANIC_SCORE_FORMULA_VERSION,
    "bearish_threshold": -0.10,
    "bullish_threshold": 0.10,
    "neg_floor": 0.0,
    "neg_span": 0.30,
    "shift_z_cap": 2.5,
    "baseline_sd_floor": 0.04,
    "fallback_shift_scale": 0.10,
}

# Empirically calibrated on 149 post-cutover Qwen3-Embedding-8B days
# (2026-07-26..2026-12-21): daily mean -0.0143, sd 0.0163, market posts p25 -0.037.
_PANIC_PROFILE_QWEN3 = {
    "name": "qwen3",
    "formula_version": PANIC_SCORE_FORMULA_VERSION,
    "bearish_threshold": -0.05,
    "bullish_threshold": 0.05,
    "neg_floor": 0.045,
    "neg_span": 0.10,
    "shift_z_cap": 2.5,
    "baseline_sd_floor": 0.015,
    "fallback_shift_scale": 0.04,
}

# Calibration profile for structured OpenRouter LLM scoring (direct [-1, +1] range).
_PANIC_PROFILE_LLM = {
    "name": "llm",
    "formula_version": PANIC_SCORE_FORMULA_VERSION_LLM,
    "bearish_threshold": -0.25,
    "bullish_threshold": 0.25,
    "neg_floor": 0.10,
    "neg_span": 0.65,
    "shift_z_cap": 2.5,
    "baseline_sd_floor": 0.08,
    "fallback_shift_scale": 0.25,
}

# Empirically validated on 135 rolling days (9,468 paired posts, 2026-07-26..2026-12-21;
# docs/jev_causal_study_202612.md): p25=20.9, p50=31.9, p75=41.6, max=69.4
# (20% Calm / 50% Moderate / 25% Elevated / 4.4% High Panic).
_PANIC_PROFILE_JEV = {
    "name": "jev",
    "formula_version": PANIC_SCORE_FORMULA_VERSION_JEV,
    "bearish_threshold": -0.25,
    "bullish_threshold": 0.25,
    "neg_floor": 0.15,
    "neg_span": 0.65,
    "shift_z_cap": 2.5,
    "baseline_sd_floor": 0.08,
    "fallback_shift_scale": 0.25,
}

# Frozen empirical calibration for the 2026-07-25 cutover from local MiniLM
# scores to the Qwen3-Embedding-8B pipeline. These are display-alignment
# coefficients, not a validated correction of true sentiment.
_MODEL_CUTOVER_DB = "2026-07-25 14:49:03"
_MODEL_CUTOVER_ISO = "2026-07-25T14:49:03Z"
_MODEL_CUTOVER_METADATA = {
    "method": "affine_mean_std",
    "experimental": True,
    "cutover_at": _MODEL_CUTOVER_ISO,
    "previous_model": PREVIOUS_SENTIMENT_MODEL,
    "current_model": CURRENT_SENTIMENT_MODEL,
    "slope": 0.54302,
    "intercept": 0.04702,
    "calibration_start": "2026-01-01",
    "calibration_end": "2026-12-17",
    "legacy_calibration_posts": 22648,
    "current_calibration_posts": 10562,
    "calibration_note": (
        "Frozen empirical calibration over 2026-01-01 to 2026-12-17; "
        "coefficients are not automatically re-fit as new posts accumulate."
    ),
    "description": (
        "Experimental affine alignment of pre-cutover MiniLM scores to the "
        "post-cutover Qwen3-Embedding-8B score distribution. Aligns different "
        "time periods and may remove real sentiment differences; raw scores "
        "remain available and unchanged."
    ),
}


def get_db_connection(db_path: str = "data/sentiment.db") -> sqlite3.Connection:
    """Get a database connection with row factory."""
    conn = connect_sqlite(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def get_published_weight_table(conn: sqlite3.Connection) -> str:
    """Use versioned weights when the database has been migrated."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = ?",
        ("active_source_weights",),
    ).fetchone()
    return "active_source_weights" if row else "source_weights"


def get_latest_sentiment(conn: sqlite3.Connection) -> dict:
    """Get the latest aggregated sentiment metrics from user_sentiment_scores, weighted by learned beliefs.

    Panic/FOMO indices are calculated as:
    - Percentage of posts with non-zero fear/euphoria signals
    - Weighted by the intensity of those signals
    This makes the indices more dynamic and meaningful than simple averaging.

    Uses rolling windows with fallback: 4 hours -> 24 hours -> 7 days
    """
    weight_table = get_published_weight_table(conn)

    # Try progressively longer windows until we find data
    for hours in [4, 24, 168]:  # 4h, 24h, 7 days
        hours_modifier = f"'-{hours} hours'"
        cursor = conn.execute(
            f"""
            WITH source_averages AS (
                SELECT
                    sr.source,
                    AVG(uss.final_score) as avg_score,
                    -- Calculate percentage of posts with fear signals, weighted by intensity
                    SUM(CASE WHEN uss.fear_index > 0 THEN 1.0 ELSE 0 END) / COUNT(*) as fear_pct,
                    AVG(CASE WHEN uss.fear_index > 0 THEN uss.fear_index ELSE NULL END) as fear_intensity,
                    -- Calculate percentage of posts with euphoria signals, weighted by intensity
                    SUM(CASE WHEN uss.euphoria_index > 0 THEN 1.0 ELSE 0 END) / COUNT(*) as euphoria_pct,
                    AVG(CASE WHEN uss.euphoria_index > 0 THEN uss.euphoria_index ELSE NULL END) as euphoria_intensity,
                    AVG(uss.activity_level) as avg_activity,
                    COUNT(*) as sample_count,
                    MAX(uss.timestamp) as latest_timestamp
                FROM user_sentiment_scores uss
                JOIN sentiment_raw sr ON uss.raw_id = sr.id
                WHERE uss.timestamp >= {iso_cutoff_sql(hours_modifier)}
                  AND uss.final_score IS NOT NULL
                GROUP BY sr.source
            )
            SELECT
                SUM(
                    CASE WHEN COALESCE(sw.is_contrarian, 0) = 1
                         THEN -sa.avg_score
                         ELSE sa.avg_score
                    END * COALESCE(sw.weight, 0.01) * sa.sample_count
                ) / NULLIF(SUM(COALESCE(sw.weight, 0.01) * sa.sample_count), 0) as sentiment_score,
                -- Combine percentage and intensity: sqrt(pct * intensity) gives balanced signal
                AVG(sa.fear_pct * COALESCE(sa.fear_intensity, 0.5)) as fear_index,
                AVG(sa.euphoria_pct * COALESCE(sa.euphoria_intensity, 0.5)) as euphoria_index,
                -- Also provide raw percentages for display
                AVG(sa.fear_pct) as fear_pct,
                AVG(sa.euphoria_pct) as euphoria_pct,
                AVG(sa.avg_activity) as activity_level,
                MAX(sa.latest_timestamp) as latest_timestamp,
                SUM(sa.sample_count) as sample_count
            FROM source_averages sa
            LEFT JOIN {weight_table} sw ON sa.source = sw.source
            """
        )
        row = cursor.fetchone()

        if row and row["sentiment_score"] is not None:
            # Use percentage-based calculation for more dynamic indices
            fear_pct = row["fear_pct"] or 0.0
            euphoria_pct = row["euphoria_pct"] or 0.0

            return {
                "sentiment_score": row["sentiment_score"],
                # Show percentage of posts with fear/euphoria signals (more intuitive)
                "fear_index": fear_pct,
                "euphoria_index": euphoria_pct,
                "activity_level": row["activity_level"] or 0.0,
                "timestamp": row["latest_timestamp"],
                "sample_count": row["sample_count"] or 0,
            }

    return {
        "sentiment_score": 0.0,
        "fear_index": 0.0,
        "euphoria_index": 0.0,
        "activity_level": 0.0,
        # No observations means no observation time; never substitute request time.
        "timestamp": None,
        "sample_count": 0,
    }


def get_latest_confounders(conn: sqlite3.Connection) -> dict:
    """Get the latest confounder data (fear & greed, volatility)."""
    cursor = conn.execute(
        """
        SELECT
            fear_greed_index,
            volatility_24h,
            timestamp
        FROM confounders
        WHERE fear_greed_index IS NOT NULL OR volatility_24h IS NOT NULL
        ORDER BY timestamp DESC
        LIMIT 1
        """
    )
    row = cursor.fetchone()

    if row:
        return {
            "fear_greed_index": row["fear_greed_index"],
            "volatility_24h": row["volatility_24h"],
            "timestamp": row["timestamp"],
        }

    return {
        "fear_greed_index": None,
        "volatility_24h": None,
        "timestamp": None,
    }


def get_latest_price(conn: sqlite3.Connection, coin: str = "BTC") -> dict:
    """Get the latest price data for a coin."""
    cursor = conn.execute(
        """
        SELECT
            price_usd,
            timestamp
        FROM price_data
        WHERE coin = ?
        ORDER BY timestamp DESC
        LIMIT 1
        """,
        (coin,),
    )
    row = cursor.fetchone()

    if row:
        return {
            "price": row["price_usd"],
            "timestamp": row["timestamp"],
        }

    return {"price": None, "timestamp": None}


def get_price_change(
    conn: sqlite3.Connection, coin: str = "BTC", hours: int = 24
) -> Optional[float]:
    """Calculate price change over the specified hours."""
    cursor = conn.execute(
        """
        SELECT price_usd, timestamp
        FROM price_data
        WHERE coin = ?
        ORDER BY timestamp DESC
        LIMIT 1
        """,
        (coin,),
    )
    latest = cursor.fetchone()

    if not latest:
        return None

    # Get price from N hours ago
    cursor = conn.execute(
        """
        SELECT price_usd
        FROM price_data
        WHERE coin = ?
          AND datetime(timestamp) <= datetime(?, '-' || ? || ' hours')
        ORDER BY timestamp DESC
        LIMIT 1
        """,
        (coin, latest["timestamp"], hours),
    )
    old = cursor.fetchone()

    if not old or old["price_usd"] == 0:
        return None

    return ((latest["price_usd"] - old["price_usd"]) / old["price_usd"]) * 100


def get_sentiment_history(
    conn: sqlite3.Connection, days: int = 30
) -> list[dict]:
    """Get sentiment history with rolling 4-hour windows for smooth, continuous values.

    Uses hourly buckets with rolling 4-hour aggregation to avoid midnight UTC resets.
    Each data point represents the aggregated sentiment from the previous 4 hours.
    """
    # First get hourly aggregates
    cursor = conn.execute(
        f"""
        SELECT
            strftime('%Y-%m-%d %H:00:00', timestamp) as hour,
            AVG(final_score) as sentiment_score,
            SUM(CASE WHEN fear_index > 0 THEN 1.0 ELSE 0 END) as fear_posts,
            SUM(CASE WHEN euphoria_index > 0 THEN 1.0 ELSE 0 END) as euphoria_posts,
            SUM(activity_level) as total_activity,
            COUNT(*) as sample_count
        FROM user_sentiment_scores
        WHERE timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
          AND final_score IS NOT NULL
        GROUP BY strftime('%Y-%m-%d %H', timestamp)
        ORDER BY hour ASC
        """,
        (days,),
    )

    hourly_data = [dict(row) for row in cursor.fetchall()]

    if not hourly_data:
        return []

    # Calculate rolling 4-hour aggregates
    results = []
    for i, row in enumerate(hourly_data):
        # Look back 4 hours (current hour + 3 previous)
        window_start = max(0, i - 3)
        window = hourly_data[window_start : i + 1]

        total_posts = sum(w["sample_count"] for w in window)
        if total_posts > 0:
            # Weighted average for sentiment score
            sentiment = (
                sum(w["sentiment_score"] * w["sample_count"] for w in window)
                / total_posts
            )
            # Percentage of posts with fear/euphoria signals across the window
            fear_pct = sum(w["fear_posts"] for w in window) / total_posts
            euphoria_pct = sum(w["euphoria_posts"] for w in window) / total_posts
            activity = sum(w["total_activity"] for w in window) / total_posts
        else:
            sentiment = fear_pct = euphoria_pct = activity = 0.0

        results.append({
            "date": row["hour"][:10],  # YYYY-MM-DD
            "timestamp": row["hour"].replace(" ", "T") + "Z",
            "sentiment_score": sentiment,
            "fear_index": fear_pct,
            "euphoria_index": euphoria_pct,
            "activity_level": activity,
            "sample_count": total_posts,
        })

    return results


def get_price_history(
    conn: sqlite3.Connection, coin: str = "BTC", days: int = 30
) -> list[dict]:
    """Get daily price history for charts."""
    cursor = conn.execute(
        f"""
        SELECT
            date(timestamp) as date,
            AVG(price_usd) as price
        FROM price_data
        WHERE coin = ?
          AND timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
        GROUP BY date(timestamp)
        ORDER BY date ASC
        """,
        (coin, days),
    )

    return [
        {
            "date": row["date"],
            "price": row["price"],
        }
        for row in cursor.fetchall()
    ]


def get_fear_greed_history(conn: sqlite3.Connection, days: int = 30) -> list[dict]:
    """Get daily fear & greed index history."""
    cursor = conn.execute(
        f"""
        SELECT
            date(timestamp) as date,
            AVG(fear_greed_index) as fear_greed_index
        FROM confounders
        WHERE timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
          AND fear_greed_index IS NOT NULL
        GROUP BY date(timestamp)
        ORDER BY date ASC
        """,
        (days,),
    )

    return [
        {
            "date": row["date"],
            "fear_greed_index": int(row["fear_greed_index"])
            if row["fear_greed_index"]
            else None,
        }
        for row in cursor.fetchall()
    ]


def get_source_weights(conn: sqlite3.Connection) -> list[dict]:
    """Get source accuracy rankings from the published weight snapshot."""
    weight_table = get_published_weight_table(conn)
    cursor = conn.execute(
        f"""
        SELECT
            source,
            weight,
            accuracy,
            is_contrarian,
            sample_size,
            last_updated
        FROM {weight_table}
        ORDER BY weight DESC
        """
    )

    sources = []
    last_updated = None

    for row in cursor.fetchall():
        sources.append(
            {
                "source": row["source"],
                "weight": row["weight"],
                "accuracy": row["accuracy"],
                "is_contrarian": bool(row["is_contrarian"]),
                "sample_size": int(row["sample_size"]) if row["sample_size"] else 0,
            }
        )
        if row["last_updated"]:
            last_updated = row["last_updated"]

    return {"sources": sources, "last_updated": last_updated}


def get_history_explorer(conn: sqlite3.Connection, days: int = 365) -> dict:
    """Get daily historical averages over an explicit UTC calendar window.

    Unlike ``get_sentiment_history`` (hourly rolling 4h values), this returns one
    row per UTC day, including days with no observations, so charts can show
    gaps without inventing zero sentiment or zero prices.
    """
    if days < 1:
        raise ValueError("days must be at least 1")

    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    end_exclusive = today + timedelta(days=1)
    start_bound = start.isoformat()
    end_bound = end_exclusive.isoformat()
    bounds = (start_bound, end_bound)

    slope = _MODEL_CUTOVER_METADATA["slope"]
    intercept = _MODEL_CUTOVER_METADATA["intercept"]
    previous_model = _MODEL_CUTOVER_METADATA["previous_model"]

    # Prefer explicit scorer provenance when available. Older rows predating the
    # scoring_model column fall back to normalized write time, then post time.
    # SQLite datetime() parses both SQL and ISO forms and converts numeric UTC
    # offsets to UTC, so timestamps with offsets compare against the naive UTC
    # cutover value correctly.
    columns = {
        row["name"] if isinstance(row, sqlite3.Row) else row[1]
        for row in conn.execute("PRAGMA table_info(user_sentiment_scores)").fetchall()
    }
    has_scoring_model = "scoring_model" in columns
    has_raw_join = (
        "raw_id" in columns
        and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sentiment_raw'"
        ).fetchone()
        is not None
    )
    table_alias = "uss." if has_raw_join else ""
    from_clause = (
        "FROM user_sentiment_scores uss JOIN sentiment_raw sr ON uss.raw_id = sr.id"
        if has_raw_join
        else "FROM user_sentiment_scores"
    )
    market_clause = f"AND {sql_market_reddit_filter('sr.source')}" if has_raw_join else ""

    if has_scoring_model:
        legacy_expr = (
            f"(COALESCE({table_alias}scoring_model = ?, 0) OR ({table_alias}scoring_model IS NULL AND ("
            f"({table_alias}created_at IS NOT NULL AND datetime({table_alias}created_at) < datetime(?)) OR "
            f"({table_alias}created_at IS NULL AND datetime({table_alias}timestamp) < datetime(?)))))"
        )
        current_expr = (
            f"(COALESCE({table_alias}scoring_model = ?, 0) "
            f"OR LOWER(COALESCE({table_alias}scoring_model, '')) LIKE 'typesafe/jev%' "
            f"OR ({table_alias}scoring_model IS NULL AND ("
            f"({table_alias}created_at IS NOT NULL AND datetime({table_alias}created_at) >= datetime(?)) OR "
            f"({table_alias}created_at IS NULL AND datetime({table_alias}timestamp) >= datetime(?)))))"
        )
        legacy_params = (previous_model, _MODEL_CUTOVER_DB, _MODEL_CUTOVER_DB)
        current_params = (
            _MODEL_CUTOVER_METADATA["current_model"],
            _MODEL_CUTOVER_DB,
            _MODEL_CUTOVER_DB,
        )
    else:
        legacy_expr = (
            f"(({table_alias}created_at IS NOT NULL AND datetime({table_alias}created_at) < datetime(?)) OR "
            f"({table_alias}created_at IS NULL AND datetime({table_alias}timestamp) < datetime(?)))"
        )
        current_expr = (
            f"(({table_alias}created_at IS NOT NULL AND datetime({table_alias}created_at) >= datetime(?)) OR "
            f"({table_alias}created_at IS NULL AND datetime({table_alias}timestamp) >= datetime(?)))"
        )
        legacy_params = (_MODEL_CUTOVER_DB, _MODEL_CUTOVER_DB)
        current_params = (_MODEL_CUTOVER_DB, _MODEL_CUTOVER_DB)

    sentiment_cursor = conn.execute(
        f"""
        SELECT
            date({table_alias}timestamp) as date,
            AVG({table_alias}final_score) as sentiment_score,
            AVG(
                CASE
                    WHEN {legacy_expr}
                    THEN MIN(1.0, MAX(-1.0, ? * {table_alias}final_score + ?))
                    ELSE {table_alias}final_score
                END
            ) as adjusted_sentiment_score,
            COUNT(*) as sample_count,
            SUM(CASE WHEN {legacy_expr} THEN 1 ELSE 0 END) as legacy_sample_count,
            SUM(CASE WHEN {current_expr} THEN 1 ELSE 0 END) as current_sample_count
        {from_clause}
        WHERE {table_alias}timestamp >= ?
          AND {table_alias}timestamp < ?
          AND {table_alias}final_score IS NOT NULL
          {market_clause}
        GROUP BY date({table_alias}timestamp)
        ORDER BY date ASC
        """,
        (
            *legacy_params,
            slope,
            intercept,
            *legacy_params,
            *current_params,
            *bounds,
        ),
    )
    sentiment_by_date = {row["date"]: row for row in sentiment_cursor.fetchall()}

    # Live current-model post count for frozen-calibration drift disclosure.
    live_current_cursor = conn.execute(
        f"""
        SELECT COUNT(*) as count
        {from_clause}
        WHERE {table_alias}final_score IS NOT NULL
          AND COALESCE(({current_expr}), 0)
          {market_clause}
        """,
        current_params,
    )
    live_current_posts = int(live_current_cursor.fetchone()["count"] or 0)

    active_model: Optional[str] = CURRENT_SENTIMENT_MODEL
    if has_scoring_model:
        active_row = conn.execute(
            f"""
            SELECT {table_alias}scoring_model
            {from_clause}
            WHERE {table_alias}scoring_model IS NOT NULL
              AND TRIM({table_alias}scoring_model) != ''
              {market_clause}
            ORDER BY {table_alias}timestamp DESC, {table_alias}id DESC
            LIMIT 1
            """
        ).fetchone()
        if active_row and active_row["scoring_model"]:
            active_model = str(active_row["scoring_model"])

    price_cursor = conn.execute(
        """
        SELECT
            date(timestamp) as date,
            AVG(price_usd) as btc_price
        FROM price_data
        WHERE coin = 'BTC'
          AND timestamp >= ?
          AND timestamp < ?
          AND price_usd IS NOT NULL
        GROUP BY date(timestamp)
        ORDER BY date ASC
        """,
        bounds,
    )
    price_by_date = {row["date"]: row for row in price_cursor.fetchall()}

    fear_greed_cursor = conn.execute(
        """
        SELECT
            date(timestamp) as date,
            AVG(fear_greed_index) as fear_greed_index
        FROM confounders
        WHERE timestamp >= ?
          AND timestamp < ?
          AND fear_greed_index IS NOT NULL
        GROUP BY date(timestamp)
        ORDER BY date ASC
        """,
        bounds,
    )
    fear_greed_by_date = {row["date"]: row for row in fear_greed_cursor.fetchall()}

    data = []
    for offset in range(days):
        date = (start + timedelta(days=offset)).isoformat()
        sentiment_row = sentiment_by_date.get(date)
        price_row = price_by_date.get(date)
        fear_greed_row = fear_greed_by_date.get(date)

        data.append(
            {
                "date": date,
                "sentiment_score": (
                    round(sentiment_row["sentiment_score"], 4)
                    if sentiment_row and sentiment_row["sentiment_score"] is not None
                    else None
                ),
                "adjusted_sentiment_score": (
                    round(sentiment_row["adjusted_sentiment_score"], 4)
                    if sentiment_row
                    and sentiment_row["adjusted_sentiment_score"] is not None
                    else None
                ),
                "legacy_sample_count": (
                    int(sentiment_row["legacy_sample_count"] or 0)
                    if sentiment_row
                    else 0
                ),
                "current_sample_count": (
                    int(sentiment_row["current_sample_count"] or 0)
                    if sentiment_row
                    else 0
                ),
                "btc_price": (
                    round(price_row["btc_price"], 2)
                    if price_row and price_row["btc_price"] is not None
                    else None
                ),
                "fear_greed_index": (
                    int(round(fear_greed_row["fear_greed_index"]))
                    if fear_greed_row and fear_greed_row["fear_greed_index"] is not None
                    else None
                ),
                "sample_count": int(sentiment_row["sample_count"]) if sentiment_row else 0,
            }
        )

    return {
        "days": days,
        "start_date": start.isoformat(),
        "end_date": today.isoformat(),
        "model_adjustment": {
            **_MODEL_CUTOVER_METADATA,
            "active_model": active_model,
            "calibration_live_current_posts": live_current_posts,
        },
        "data": data,
    }


def merge_history_data(
    sentiment: list[dict],
    prices: list[dict],
    fear_greed: list[dict],
) -> list[dict]:
    """Merge sentiment (hourly), price (daily), and fear/greed (daily) data.

    Sentiment data is hourly with rolling 4-hour windows.
    Price and fear/greed are matched by date to each hourly sentiment point.
    """
    # Create lookup dicts by date for daily data
    price_by_date = {p["date"]: p["price"] for p in prices}
    fg_by_date = {f["date"]: f["fear_greed_index"] for f in fear_greed}

    merged = []
    for s in sentiment:
        date = s["date"]  # YYYY-MM-DD extracted from hourly timestamp
        merged.append(
            {
                "date": date,
                "timestamp": s["timestamp"],  # Preserve hourly timestamp
                "sentiment_score": s["sentiment_score"],
                "btc_price": price_by_date.get(date),
                "fear_greed_index": fg_by_date.get(date),
                # Rolling 4-hour indices
                "fear_index": s.get("fear_index", 0),
                "euphoria_index": s.get("euphoria_index", 0),
                "activity_level": s.get("activity_level", 0),
            }
        )

    return merged


def load_bayesian_beliefs(state_path: str = "data/orchestrator_state.json") -> dict:
    """Load Bayesian beliefs from orchestrator state file."""
    path = Path(state_path)
    if not path.exists():
        return {
            "beliefs": {},
            "baseline_informativeness": 0.5,
            "total_crawls": 0,
            "last_belief_update": None,
        }

    with open(path) as f:
        state = json.load(f)

    return state


def compute_beta_std(alpha: float, beta: float) -> float:
    """Compute standard deviation of Beta distribution."""
    ab = alpha + beta
    if ab <= 0:
        return 0.0
    variance = (alpha * beta) / (ab * ab * (ab + 1))
    return math.sqrt(variance)


def get_source_type_label(accuracy: Optional[float], is_contrarian: bool) -> str:
    """Get source type label based on accuracy and contrarian status."""
    if is_contrarian:
        return "Contrarian"
    if accuracy is not None and accuracy > 0.52:
        return "Momentum"
    return "Neutral"


def get_source_sentiment_history(
    conn: sqlite3.Connection, source: str, days: int = 30
) -> list[dict]:
    """Get sentiment history for a specific source with rolling 4-hour windows.

    Uses hourly buckets with rolling 4-hour aggregation for smooth values.
    """
    # Get hourly aggregates for this source
    cursor = conn.execute(
        f"""
        SELECT
            strftime('%Y-%m-%d %H:00:00', uss.timestamp) as hour,
            AVG(uss.final_score) as sentiment_score,
            SUM(CASE WHEN uss.fear_index > 0 THEN 1.0 ELSE 0 END) as fear_posts,
            SUM(CASE WHEN uss.euphoria_index > 0 THEN 1.0 ELSE 0 END) as euphoria_posts,
            SUM(uss.activity_level) as total_activity,
            COUNT(*) as sample_size
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE sr.source = ?
          AND uss.timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
          AND uss.final_score IS NOT NULL
        GROUP BY strftime('%Y-%m-%d %H', uss.timestamp)
        ORDER BY hour ASC
        """,
        (source, days),
    )

    hourly_data = [dict(row) for row in cursor.fetchall()]

    if not hourly_data:
        return []

    # Calculate rolling 4-hour aggregates
    results = []
    for i, row in enumerate(hourly_data):
        window_start = max(0, i - 3)
        window = hourly_data[window_start : i + 1]

        total_posts = sum(w["sample_size"] for w in window)
        if total_posts > 0:
            sentiment = (
                sum(w["sentiment_score"] * w["sample_size"] for w in window)
                / total_posts
            )
            fear_pct = sum(w["fear_posts"] for w in window) / total_posts
            euphoria_pct = sum(w["euphoria_posts"] for w in window) / total_posts
            activity = sum(w["total_activity"] for w in window) / total_posts
        else:
            sentiment = fear_pct = euphoria_pct = activity = 0.0

        results.append({
            "date": row["hour"][:10],
            "timestamp": row["hour"].replace(" ", "T") + "Z",
            "sentiment_score": sentiment,
            "fear_index": fear_pct,
            "euphoria_index": euphoria_pct,
            "activity_level": activity,
            "sample_size": total_posts,
        })

    return results


def get_all_sources_sentiment_history(
    conn: sqlite3.Connection, days: int = 30, min_samples: int = 10
) -> dict[str, list[dict]]:
    """Get daily sentiment history for all sources with sufficient data (user-based scoring only)."""
    # Get all sources with user_sentiment_scores data
    cursor = conn.execute(
        f"""
        SELECT DISTINCT sr.source
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
          AND uss.final_score IS NOT NULL
        GROUP BY sr.source
        HAVING COUNT(*) >= ?
        """,
        (days, min_samples),
    )

    sources = [row["source"] for row in cursor.fetchall()]

    result = {}
    for source in sources:
        history = get_source_sentiment_history(conn, source, days)
        if history:
            result[source] = history

    return result


def get_available_sources(conn: sqlite3.Connection) -> list[str]:
    """Get list of all available sources with user-based sentiment data."""
    cursor = conn.execute(
        f"""
        SELECT DISTINCT sr.source, COUNT(*) as count
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_30D)}
          AND uss.final_score IS NOT NULL
        GROUP BY sr.source
        ORDER BY count DESC
        """
    )

    return [row["source"] for row in cursor.fetchall()]


def _table_has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    """Return True if ``table`` exists and has a column named ``column``."""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _detect_calibration_profile(
    conn: sqlite3.Connection, market_filter_sql: str
) -> dict:
    """Choose Qwen3 vs legacy MiniLM thresholds from the active 24h scoring_model."""
    if not _table_has_column(conn, "user_sentiment_scores", "scoring_model"):
        return _PANIC_PROFILE_LEGACY_MINILM

    row = conn.execute(
        f"""
        SELECT uss.scoring_model, COUNT(*) AS cnt
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_24H)}
          AND uss.final_score IS NOT NULL
          AND uss.scoring_model IS NOT NULL
          AND {market_filter_sql}
        GROUP BY uss.scoring_model
        ORDER BY cnt DESC
        LIMIT 1
        """
    ).fetchone()
    if row and row["scoring_model"]:
        model_id = str(row["scoring_model"])
        model_lower = model_id.lower()
        if "jev" in model_lower or model_lower.startswith("typesafe/"):
            return {**_PANIC_PROFILE_JEV, "scoring_model": model_id}
        if model_lower.startswith("llm/"):
            return {**_PANIC_PROFILE_LLM, "scoring_model": model_id}
        if "qwen" in model_lower:
            return {**_PANIC_PROFILE_QWEN3, "scoring_model": model_id}
        return {**_PANIC_PROFILE_LEGACY_MINILM, "scoring_model": model_id}
    return {**_PANIC_PROFILE_LEGACY_MINILM, "scoring_model": None}


def _classify_crowd_regime(
    panic_score: float,
    fear_greed_index: Optional[int],
    activity_ratio: Optional[float],
) -> tuple[str, str]:
    """Classify the descriptive crowd regime without making predictive claims."""
    if panic_score >= 60:
        return ("acute_panic", "Acute Panic")
    if (
        fear_greed_index is not None
        and fear_greed_index <= 25
        and activity_ratio is not None
        and activity_ratio <= 0.65
    ):
        return ("quiet_fear", "Quiet Fear (Apathy)")
    if panic_score >= 40:
        return ("elevated_stress", "Elevated Stress")
    if (
        fear_greed_index is not None
        and fear_greed_index <= 25
        and panic_score < 40
    ):
        return ("divergent_calm", "Market Fear, Calm Crowd")
    if panic_score < 20:
        return ("calm", "Calm")
    return ("moderate", "Moderate")


def get_reddit_panic_score(conn: sqlite3.Connection) -> dict:
    """Calculate panic score from market-discussion Reddit posts in the last 24 hours.

    Uses a 5-component additive formula (0-100) calibrated to the active scoring
    model while excluding exchange-support, wallet-help, scam-report, and tax
    subreddits so non-market complaints do not distort the negative tail:
    A. Bearish post share (0-25 pts) — share below model bearish threshold
    B. Relative sentiment shift (0-25 pts) — 24h mean vs 60-day rolling baseline
    C. Negative intensity (0-20 pts) — severity of negative-scoring posts
    D. Market fear context (0-25 pts) — inverted crypto Fear & Greed Index
    E. Explicit fear language (0-5 pts) — literal fear-phrase triggers
    """
    market_filter = sql_market_reddit_filter("sr.source")

    excluded_row = conn.execute(
        f"""
        SELECT COUNT(*) AS excluded_count
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_24H)}
          AND uss.final_score IS NOT NULL
          AND LOWER(TRIM(sr.source)) LIKE 'reddit_%'
          AND NOT ({market_filter})
        """
    ).fetchone()
    excluded_non_market = int(excluded_row["excluded_count"]) if excluded_row else 0

    profile = _detect_calibration_profile(conn, market_filter)
    active_formula_version = profile["formula_version"]
    active_scoring_model = profile.get("scoring_model")
    bearish_thr = profile["bearish_threshold"]
    bullish_thr = profile["bullish_threshold"]

    # 1. Get current 24h market-discussion Reddit sentiment data
    cursor = conn.execute(
        f"""
        SELECT
            COUNT(*) as total_posts,
            SUM(CASE WHEN uss.final_score < ? THEN 1 ELSE 0 END) as bearish_posts,
            SUM(CASE WHEN uss.final_score > ? THEN 1 ELSE 0 END) as bullish_posts,
            SUM(CASE WHEN uss.fear_index > 0 THEN 1 ELSE 0 END) as explicit_fear_posts,
            AVG(uss.final_score) as avg_sentiment,
            AVG(CASE WHEN uss.final_score < 0 THEN uss.final_score ELSE NULL END) as avg_negative_sentiment,
            MIN(uss.final_score) as most_negative,
            MAX(uss.timestamp) as latest_timestamp
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_24H)}
          AND uss.final_score IS NOT NULL
          AND {market_filter}
        """,
        (bearish_thr, bullish_thr),
    )
    row = cursor.fetchone()

    if not row or row["total_posts"] == 0:
        return {
            "panic_score": 0,
            "total_posts": 0,
            "bearish_posts": 0,
            "bullish_posts": 0,
            "avg_sentiment": 0,
            "sentiment_label": "No Data",
            "window_hours": 24,
            "as_of": None,
            "baseline_sentiment": None,
            "fear_greed_index": None,
            "fear_greed_as_of": None,
            "components": [],
            "panic_score_24h_ago": None,
            "panic_score_24h_delta": None,
            "previous_sentiment_label": None,
            "formula_version": active_formula_version,
            "scoring_model": active_scoring_model,
            "bearish_threshold": bearish_thr,
            "baseline_window_days": None,
            "baseline_daily_posts": None,
            "activity_ratio": None,
            "sample_confidence": "none",
            "crowd_regime": None,
            "crowd_regime_label": None,
            "excluded_non_market_posts": excluded_non_market,
        }

    total = row["total_posts"]
    bearish_posts = row["bearish_posts"] or 0
    bullish_posts = row["bullish_posts"] or 0
    explicit_fear = row["explicit_fear_posts"] or 0
    avg_sentiment = row["avg_sentiment"] or 0
    avg_negative = row["avg_negative_sentiment"] or 0

    # 2. Get 60-day rolling daily baseline (excluding last 24h).
    # For Qwen3, include untagged rows written on or after the 2026-07-25
    # cutover so older post-cutover Qwen3 history (which predates the
    # scoring_model column) is preserved, while excluding explicitly legacy
    # MiniLM rows and pre-cutover untagged rows.
    model_baseline_clause = ""
    baseline_params: tuple = ()
    has_scoring_model = _table_has_column(conn, "user_sentiment_scores", "scoring_model")
    has_created_at = _table_has_column(conn, "user_sentiment_scores", "created_at")
    if profile["name"] == "jev" and has_scoring_model:
        model_baseline_clause = (
            "AND (LOWER(COALESCE(uss.scoring_model, '')) LIKE '%jev%' "
            "OR LOWER(COALESCE(uss.scoring_model, '')) LIKE 'typesafe/%')"
        )
    elif profile["name"] == "llm" and has_scoring_model:
        model_baseline_clause = "AND LOWER(COALESCE(uss.scoring_model, '')) LIKE 'llm/%'"
    elif profile["name"] == "qwen3" and has_scoring_model:
        if has_created_at:
            model_baseline_clause = (
                "AND (LOWER(COALESCE(uss.scoring_model, '')) LIKE '%qwen%' "
                "OR (uss.scoring_model IS NULL AND ("
                "(uss.created_at IS NOT NULL AND datetime(uss.created_at) >= datetime(?)) "
                "OR (uss.created_at IS NULL AND datetime(uss.timestamp) >= datetime(?))"
                ")))"
            )
            baseline_params = (_MODEL_CUTOVER_DB, _MODEL_CUTOVER_DB)
        else:
            model_baseline_clause = (
                "AND (LOWER(COALESCE(uss.scoring_model, '')) LIKE '%qwen%' "
                "OR (uss.scoring_model IS NULL AND datetime(uss.timestamp) >= datetime(?)))"
            )
            baseline_params = (_MODEL_CUTOVER_DB,)

    prior_days = conn.execute(
        f"""
        SELECT
            substr(uss.timestamp, 1, 10) AS day,
            AVG(uss.final_score) AS day_mean,
            COUNT(*) AS day_posts
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_61D)}
          AND uss.timestamp < {iso_cutoff_sql(_MOD_24H)}
          AND uss.final_score IS NOT NULL
          AND {market_filter}
          {model_baseline_clause}
        GROUP BY substr(uss.timestamp, 1, 10)
        ORDER BY day ASC
        """,
        baseline_params,
    ).fetchall()
    day_means = [r["day_mean"] for r in prior_days if r["day_mean"] is not None]
    baseline_window_days = len(day_means) if day_means else None

    # Daily market post volume is model-independent, so always compute the
    # 60-day median activity baseline across all scored market Reddit posts.
    volume_days = conn.execute(
        f"""
        SELECT
            substr(uss.timestamp, 1, 10) AS day,
            COUNT(*) AS day_posts
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_61D)}
          AND uss.timestamp < {iso_cutoff_sql(_MOD_24H)}
          AND uss.final_score IS NOT NULL
          AND {market_filter}
        GROUP BY substr(uss.timestamp, 1, 10)
        ORDER BY day ASC
        """
    ).fetchall()
    vol_day_counts = [int(r["day_posts"]) for r in volume_days]

    # 3. Get latest Fear & Greed Index from confounders
    fgi_row = conn.execute(
        """
        SELECT fear_greed_index, timestamp
        FROM confounders
        WHERE fear_greed_index IS NOT NULL AND fear_greed_index > 0
        ORDER BY timestamp DESC
        LIMIT 1
        """
    ).fetchone()
    fear_greed_index = fgi_row["fear_greed_index"] if fgi_row else None
    fear_greed_as_of = fgi_row["timestamp"] if fgi_row else None

    # Calculate panic score (0-100) using 5 components
    bearish_pct = bearish_posts / total if total > 0 else 0

    # A. Absolute bearish share (0-25 points)
    base_panic = bearish_pct * 25

    # B. Relative sentiment shift vs 60-day rolling baseline (0-25 points)
    baseline_sentiment: Optional[float] = None
    baseline_daily_posts: Optional[float] = None
    activity_ratio: Optional[float] = None
    if len(vol_day_counts) >= 7:
        baseline_daily_posts = round(float(statistics.median(vol_day_counts)), 1)
        activity_ratio = (
            round(total / baseline_daily_posts, 2) if baseline_daily_posts > 0 else None
        )

    if len(day_means) >= 7:
        baseline_sentiment = statistics.mean(day_means)
        baseline_sd = max(statistics.stdev(day_means), profile["baseline_sd_floor"])
        shift_z = (baseline_sentiment - avg_sentiment) / baseline_sd
        relative_panic = min(25.0, max(0.0, (shift_z / profile["shift_z_cap"]) * 25.0))
        relative_label = "Shift vs 60-day baseline"
        relative_detail = (
            f"24h mean {avg_sentiment:+.3f} vs {len(day_means)}d mean "
            f"{baseline_sentiment:+.3f} ({shift_z:+.1f}σ; "
            f"{profile['shift_z_cap']:.1f}σ reaches cap)"
        )
        relative_available = True
    elif day_means:
        baseline_sentiment = statistics.mean(day_means)
        sentiment_delta = baseline_sentiment - avg_sentiment
        relative_panic = min(
            25.0, max(0.0, sentiment_delta / profile["fallback_shift_scale"] * 25.0)
        )
        relative_label = f"Shift vs {len(day_means)}-day baseline"
        relative_detail = (
            f"24h mean {avg_sentiment:+.3f} vs {len(day_means)}d baseline "
            f"{baseline_sentiment:+.3f}"
        )
        relative_available = True
    else:
        relative_panic = max(
            0.0, min(25.0, -avg_sentiment / (profile["fallback_shift_scale"] * 0.5) * 25.0)
        )
        relative_label = "Shift vs 60-day baseline"
        relative_detail = (
            f"No prior baseline; fallback used 24h mean {avg_sentiment:+.3f}"
        )
        relative_available = False

    # C. Negative intensity (0-20 points)
    neg_floor = profile["neg_floor"]
    neg_span = profile["neg_span"]
    intensity_cap = -(neg_floor + neg_span)
    if avg_negative:
        intensity = min(1.0, max(0.0, (abs(avg_negative) - neg_floor) / neg_span))
    else:
        intensity = 0.0
    intensity_panic = intensity * 20.0

    # D. Market fear context (0-25 points)
    # Inverted Fear & Greed Index: FGI=0 (extreme fear) → 25 pts, FGI=100 (greed) → 0 pts
    if fear_greed_index is not None:
        fgi_panic = (100 - fear_greed_index) / 100.0 * 25
    else:
        fgi_panic = 0

    # E. Fear keyword bonus (0-5 points)
    fear_bonus = min(5, (explicit_fear / total) * 20) if total > 0 else 0

    panic_score = min(
        100, max(0, base_panic + relative_panic + intensity_panic + fgi_panic + fear_bonus)
    )

    # Determine label
    if panic_score >= 60:
        label = "High Panic"
    elif panic_score >= 40:
        label = "Elevated"
    elif panic_score >= 20:
        label = "Moderate"
    else:
        label = "Calm"

    rounded_panic = round(panic_score, 1)
    sample_confidence = "thin" if total < 20 else "normal"
    crowd_regime, crowd_regime_label = _classify_crowd_regime(
        rounded_panic, fear_greed_index, activity_ratio
    )

    if avg_negative is not None and avg_negative != 0:
        if neg_floor > 0:
            intensity_detail = (
                f"Average negative-post score {avg_negative:+.3f} "
                f"({-neg_floor:+.3f} floor to {intensity_cap:+.3f} cap)"
            )
        else:
            intensity_detail = (
                f"Average negative-post score {avg_negative:+.3f}; "
                f"{intensity_cap:+.2f} reaches the cap"
            )
    else:
        intensity_detail = "No negative posts in the 24-hour window"

    # Return the inputs behind the headline score from this same calculation.
    # The caller can explain the number without re-deriving a second version.
    components = [
        {
            "key": "bearish_share",
            "label": "Bearish post share",
            "points": round(base_panic, 1),
            "max_points": 25,
            "available": True,
            "detail": f"{bearish_posts} of {total} market posts scored below {bearish_thr:+.2f}",
        },
        {
            "key": "relative_shift",
            "label": relative_label,
            "points": round(relative_panic, 1),
            "max_points": 25,
            "available": relative_available,
            "detail": relative_detail,
        },
        {
            "key": "negative_intensity",
            "label": "Negative post intensity",
            "points": round(intensity_panic, 1),
            "max_points": 20,
            "available": True,
            "detail": intensity_detail,
        },
        {
            "key": "market_fear",
            "label": "Market fear context",
            "points": round(fgi_panic, 1),
            "max_points": 25,
            "available": fear_greed_index is not None,
            "detail": (
                f"Fear & Greed at {fear_greed_index}/100; lower readings add more points"
                if fear_greed_index is not None
                else "Fear & Greed unavailable; 0 of 25 points assigned"
            ),
        },
        {
            "key": "fear_language",
            "label": "Explicit fear language",
            "points": round(fear_bonus, 1),
            "max_points": 5,
            "available": True,
            "detail": (
                f"{explicit_fear} of {total} market posts flagged with explicit "
                "fear/capitulation signals"
                if profile["name"] == "jev"
                else f"{explicit_fear} of {total} market posts contain a literal fear phrase"
            ),
        },
    ]

    comparison = get_panic_score_24h_comparison(
        conn, rounded_panic, formula_version=active_formula_version
    )

    return {
        "panic_score": rounded_panic,
        "total_posts": total,
        "bearish_posts": bearish_posts,
        "bullish_posts": bullish_posts,
        "avg_sentiment": round(avg_sentiment, 3) if avg_sentiment else 0,
        "sentiment_label": label,
        "window_hours": 24,
        "as_of": row["latest_timestamp"],
        "baseline_sentiment": (
            round(baseline_sentiment, 3) if baseline_sentiment is not None else None
        ),
        "fear_greed_index": fear_greed_index,
        "fear_greed_as_of": fear_greed_as_of,
        "components": components,
        "formula_version": active_formula_version,
        "scoring_model": active_scoring_model,
        "bearish_threshold": bearish_thr,
        "baseline_window_days": baseline_window_days,
        "baseline_daily_posts": baseline_daily_posts,
        "activity_ratio": activity_ratio,
        "sample_confidence": sample_confidence,
        "crowd_regime": crowd_regime,
        "crowd_regime_label": crowd_regime_label,
        "excluded_non_market_posts": excluded_non_market,
        **comparison,
    }


def _panic_snapshots_table_exists(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'panic_score_snapshots'"
    ).fetchone()
    return row is not None


def _ensure_panic_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS panic_score_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME NOT NULL,
            panic_score FLOAT NOT NULL,
            sentiment_label VARCHAR(50) NOT NULL,
            total_posts INTEGER NOT NULL,
            avg_sentiment FLOAT,
            fear_greed_index INTEGER,
            formula_version VARCHAR(50) NOT NULL DEFAULT 'v1_legacy',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    if not _table_has_column(conn, "panic_score_snapshots", "formula_version"):
        conn.execute(
            "ALTER TABLE panic_score_snapshots "
            "ADD COLUMN formula_version VARCHAR(50) NOT NULL DEFAULT 'v1_legacy'"
        )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_panic_score_snapshots_time
        ON panic_score_snapshots(timestamp)
        """
    )


def get_latest_panic_score_snapshot(
    conn: sqlite3.Connection,
    formula_version: Optional[str] = None,
) -> Optional[dict]:
    """Return the most recent persisted Panic Score snapshot, if any."""
    if not _panic_snapshots_table_exists(conn):
        return None
    has_version = _table_has_column(conn, "panic_score_snapshots", "formula_version")
    if formula_version is not None:
        if not has_version:
            if formula_version != LEGACY_PANIC_FORMULA_VERSION:
                return None
            row = conn.execute(
                """
                SELECT timestamp, panic_score, sentiment_label, total_posts,
                       avg_sentiment, fear_greed_index
                FROM panic_score_snapshots
                ORDER BY timestamp DESC, id DESC
                LIMIT 1
                """
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT timestamp, panic_score, sentiment_label, total_posts,
                       avg_sentiment, fear_greed_index, formula_version
                FROM panic_score_snapshots
                WHERE formula_version = ?
                ORDER BY timestamp DESC, id DESC
                LIMIT 1
                """,
                (formula_version,),
            ).fetchone()
    else:
        select_cols = (
            "timestamp, panic_score, sentiment_label, total_posts, "
            "avg_sentiment, fear_greed_index, formula_version"
            if has_version
            else "timestamp, panic_score, sentiment_label, total_posts, "
            "avg_sentiment, fear_greed_index"
        )
        row = conn.execute(
            f"""
            SELECT {select_cols}
            FROM panic_score_snapshots
            ORDER BY timestamp DESC, id DESC
            LIMIT 1
            """
        ).fetchone()
    return dict(row) if row is not None else None


def record_panic_score_snapshot(
    conn: sqlite3.Connection,
    snapshot: dict,
    min_interval_minutes: int = 30,
    now: Optional[datetime] = None,
) -> bool:
    """Persist a Panic Score snapshot if the sample is valid and outside throttle.

    Intended to be called from background jobs (e.g. SignalService), never from
    read-only HTTP GET handlers.
    """
    total_posts = int(snapshot.get("total_posts") or 0)
    if total_posts <= 0:
        return False

    _ensure_panic_snapshots_table(conn)
    ts_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    formula_version = str(snapshot.get("formula_version") or PANIC_SCORE_FORMULA_VERSION)

    latest = get_latest_panic_score_snapshot(conn, formula_version=formula_version)
    if latest and min_interval_minutes > 0:
        try:
            prev_ts = datetime.fromisoformat(str(latest["timestamp"]).replace("Z", "+00:00"))
            if prev_ts.tzinfo is None:
                prev_ts = prev_ts.replace(tzinfo=timezone.utc)
            if (ts_now - prev_ts) < timedelta(minutes=min_interval_minutes):
                return False
        except ValueError:
            pass

    conn.execute(
        """
        INSERT INTO panic_score_snapshots (
            timestamp, panic_score, sentiment_label, total_posts,
            avg_sentiment, fear_greed_index, formula_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ts_now.isoformat(),
            float(snapshot["panic_score"]),
            str(snapshot["sentiment_label"]),
            total_posts,
            snapshot.get("avg_sentiment"),
            snapshot.get("fear_greed_index"),
            formula_version,
        ),
    )
    conn.commit()
    return True


def get_panic_score_24h_comparison(
    conn: sqlite3.Connection,
    current_score: float,
    now: Optional[datetime] = None,
    formula_version: Optional[str] = None,
) -> dict:
    """Look up the snapshot closest to 24h ago (within [18h, 30h] ago)."""
    empty = {
        "panic_score_24h_ago": None,
        "panic_score_24h_delta": None,
        "previous_sentiment_label": None,
    }
    if not _panic_snapshots_table_exists(conn):
        return empty

    has_version = _table_has_column(conn, "panic_score_snapshots", "formula_version")
    ts_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    target = ts_now - timedelta(hours=24)
    window_start = (ts_now - timedelta(hours=30)).isoformat()
    window_end = (ts_now - timedelta(hours=18)).isoformat()

    if formula_version is not None:
        if not has_version:
            if formula_version != LEGACY_PANIC_FORMULA_VERSION:
                return empty
            rows = conn.execute(
                """
                SELECT timestamp, panic_score, sentiment_label
                FROM panic_score_snapshots
                WHERE timestamp >= ? AND timestamp <= ?
                ORDER BY timestamp ASC
                """,
                (window_start, window_end),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT timestamp, panic_score, sentiment_label
                FROM panic_score_snapshots
                WHERE timestamp >= ? AND timestamp <= ?
                  AND formula_version = ?
                ORDER BY timestamp ASC
                """,
                (window_start, window_end, formula_version),
            ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT timestamp, panic_score, sentiment_label
            FROM panic_score_snapshots
            WHERE timestamp >= ? AND timestamp <= ?
            ORDER BY timestamp ASC
            """,
            (window_start, window_end),
        ).fetchall()
    if not rows:
        return empty

    best_row = None
    best_diff = None
    for row in rows:
        try:
            row_ts = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
            if row_ts.tzinfo is None:
                row_ts = row_ts.replace(tzinfo=timezone.utc)
            diff = abs((row_ts - target).total_seconds())
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best_row = row
        except ValueError:
            continue

    if best_row is None:
        return empty

    prev_score = round(float(best_row["panic_score"]), 1)
    return {
        "panic_score_24h_ago": prev_score,
        "panic_score_24h_delta": round(float(current_score) - prev_score, 1),
        "previous_sentiment_label": best_row["sentiment_label"],
    }


def get_source_similarity(
    conn: sqlite3.Connection,
    state_path: str = "data/orchestrator_state.json",
    lookback_days: int = 7,
    min_posts: int = 5,
) -> dict:
    """Compute GP source similarity: feature distances, nearest neighbors, and clusters.

    Returns source feature profiles, pairwise distances, and nearest neighbors
    computed from 7D sentiment feature vectors.
    """
    import numpy as np
    from scipy.spatial.distance import pdist, squareform

    # Extract features from user_sentiment_scores
    since = (
        datetime.now(timezone.utc) - timedelta(days=lookback_days)
    ).isoformat()

    cursor = conn.execute(
        """
        SELECT up.source,
               uss.final_score,
               uss.fear_index,
               uss.euphoria_index,
               uss.activity_level,
               uss.pos_count,
               uss.neg_count
        FROM user_sentiment_scores uss
        JOIN user_profiles up ON uss.user_id = up.user_id
        WHERE uss.timestamp >= ?
        ORDER BY up.source
        """,
        (since,),
    )
    rows = cursor.fetchall()

    # Group by source
    source_data: dict[str, list] = {}
    for row in rows:
        source = row["source"]
        if source not in source_data:
            source_data[source] = []
        source_data[source].append({
            "final_score": row["final_score"] or 0.0,
            "fear_index": row["fear_index"] or 0.0,
            "euphoria_index": row["euphoria_index"] or 0.0,
            "activity_level": row["activity_level"] or 0.0,
            "pos_count": row["pos_count"] or 0,
            "neg_count": row["neg_count"] or 0,
        })

    # Build feature vectors for sources with enough data
    feature_names = [
        "mean_score", "std_score", "mean_fear", "mean_euphoria",
        "mean_activity", "polarity_ratio", "log_volume",
    ]
    sources = []
    raw_features = []

    for source, records in sorted(source_data.items()):
        if len(records) < min_posts:
            continue

        scores = np.array([r["final_score"] for r in records])
        fears = np.array([r["fear_index"] for r in records])
        euphorias = np.array([r["euphoria_index"] for r in records])
        activities = np.array([r["activity_level"] for r in records])
        pos = np.array([r["pos_count"] for r in records])
        neg = np.array([r["neg_count"] for r in records])

        total_pos, total_neg = pos.sum(), neg.sum()

        features = [
            float(scores.mean()),
            float(scores.std()) if len(scores) > 1 else 0.0,
            float(fears.mean()),
            float(euphorias.mean()),
            float(activities.mean()),
            float(total_pos / (total_pos + total_neg + 1)),
            float(np.log(len(records) + 1)),
        ]
        sources.append(source)
        raw_features.append(features)

    if len(sources) < 3:
        return {"sources": [], "pairs": [], "neighbors": [], "features": []}

    X = np.array(raw_features)

    # Z-score standardize
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std < 1e-10] = 1.0
    X_std = (X - mean) / std

    # Pairwise euclidean distances
    dists = squareform(pdist(X_std, metric="euclidean"))

    # Build pairs list sorted by distance
    pairs = []
    n = len(sources)
    for i in range(n):
        for j in range(i + 1, n):
            pairs.append({
                "source1": sources[i],
                "source2": sources[j],
                "distance": round(float(dists[i, j]), 4),
            })
    pairs.sort(key=lambda x: x["distance"])

    # Nearest neighbors
    neighbors = []
    for i in range(n):
        nn = sorted(
            [(sources[j], float(dists[i, j])) for j in range(n) if j != i],
            key=lambda x: x[1],
        )
        neighbors.append({
            "source": sources[i],
            "nearest": nn[0][0] if nn else None,
            "nearest_distance": round(nn[0][1], 4) if nn else None,
            "second": nn[1][0] if len(nn) > 1 else None,
            "second_distance": round(nn[1][1], 4) if len(nn) > 1 else None,
        })

    # Feature profiles (z-scored) for display
    feature_profiles = []
    for i, source in enumerate(sources):
        profile = {"source": source, "post_count": len(source_data[source])}
        for j, fname in enumerate(feature_names):
            profile[fname] = round(float(X_std[i, j]), 3)
        feature_profiles.append(profile)

    # Heatmap matrix (distances normalized to 0-1 for color mapping)
    max_dist = dists.max() if dists.max() > 0 else 1.0
    heatmap = []
    for i in range(n):
        for j in range(n):
            heatmap.append({
                "x": sources[i],
                "y": sources[j],
                "distance": round(float(dists[i, j]), 4),
                "similarity": round(float(1 - dists[i, j] / max_dist), 4),
            })

    return {
        "sources": sources,
        "pairs": pairs,
        "neighbors": neighbors,
        "features": feature_profiles,
        "heatmap": heatmap,
        "feature_names": feature_names,
    }


def get_daily_sentiment_counts(
    conn: sqlite3.Connection, days: int = 30, source: Optional[str] = None
) -> list[dict]:
    """Get daily counts of bullish vs bearish posts.

    Returns raw counts per day for diverging bar chart visualization.
    Bull = posts with euphoria_index > 0
    Bear = posts with fear_index > 0
    Neutral = posts with neither
    """
    if source:
        cursor = conn.execute(
            f"""
            SELECT
                date(uss.timestamp) as date,
                SUM(CASE WHEN uss.euphoria_index > 0 AND uss.fear_index <= 0 THEN 1 ELSE 0 END) as bull_count,
                SUM(CASE WHEN uss.fear_index > 0 AND uss.euphoria_index <= 0 THEN 1 ELSE 0 END) as bear_count,
                SUM(CASE WHEN uss.euphoria_index > 0 AND uss.fear_index > 0 THEN 1 ELSE 0 END) as mixed_count,
                SUM(CASE WHEN uss.euphoria_index <= 0 AND uss.fear_index <= 0 THEN 1 ELSE 0 END) as neutral_count,
                COUNT(*) as total_count
            FROM user_sentiment_scores uss
            JOIN sentiment_raw sr ON uss.raw_id = sr.id
            WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
              AND uss.final_score IS NOT NULL
              AND sr.source = ?
            GROUP BY date(uss.timestamp)
            ORDER BY date ASC
            """,
            (days, source),
        )
    else:
        cursor = conn.execute(
            f"""
            SELECT
                date(uss.timestamp) as date,
                SUM(CASE WHEN uss.euphoria_index > 0 AND uss.fear_index <= 0 THEN 1 ELSE 0 END) as bull_count,
                SUM(CASE WHEN uss.fear_index > 0 AND uss.euphoria_index <= 0 THEN 1 ELSE 0 END) as bear_count,
                SUM(CASE WHEN uss.euphoria_index > 0 AND uss.fear_index > 0 THEN 1 ELSE 0 END) as mixed_count,
                SUM(CASE WHEN uss.euphoria_index <= 0 AND uss.fear_index <= 0 THEN 1 ELSE 0 END) as neutral_count,
                COUNT(*) as total_count
            FROM user_sentiment_scores uss
            WHERE uss.timestamp >= {iso_cutoff_sql(_MOD_DAYS)}
              AND uss.final_score IS NOT NULL
            GROUP BY date(uss.timestamp)
            ORDER BY date ASC
            """,
            (days,),
        )

    return [
        {
            "date": row["date"],
            "bull_count": row["bull_count"] or 0,
            "bear_count": row["bear_count"] or 0,
            "mixed_count": row["mixed_count"] or 0,
            "neutral_count": row["neutral_count"] or 0,
            "total_count": row["total_count"] or 0,
        }
        for row in cursor.fetchall()
    ]
