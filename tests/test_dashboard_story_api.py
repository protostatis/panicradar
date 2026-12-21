"""Contract tests for the data exposed to the dashboard and data explainers."""

import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crypto_sentiment_crawler.dashboard import routes

app = FastAPI()
app.include_router(routes.router)
client = TestClient(app)


SCHEMA = """
CREATE TABLE sentiment_raw (
    id INTEGER PRIMARY KEY,
    source TEXT,
    timestamp TEXT
);
CREATE TABLE user_sentiment_scores (
    id INTEGER PRIMARY KEY,
    raw_id INTEGER,
    timestamp TEXT,
    final_score REAL,
    fear_index REAL DEFAULT 0,
    euphoria_index REAL DEFAULT 0,
    activity_level REAL DEFAULT 0
);
CREATE TABLE confounders (
    timestamp TEXT,
    fear_greed_index INTEGER,
    volatility_24h REAL
);
CREATE TABLE price_data (
    timestamp TEXT,
    coin TEXT,
    price_usd REAL
);
CREATE TABLE source_weights (
    source TEXT PRIMARY KEY,
    weight REAL,
    accuracy REAL,
    is_contrarian INTEGER DEFAULT 0,
    sample_size INTEGER,
    last_updated TEXT
);
"""


def _db(tmp_path) -> sqlite3.Connection:
    path = tmp_path / "story.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def _iso(minutes_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


def _insert_post(conn, raw_id, timestamp, score, fear=0.0):
    conn.execute(
        "INSERT INTO sentiment_raw (id, source, timestamp) VALUES (?, 'reddit_bitcoin', ?)",
        (raw_id, timestamp),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(raw_id, timestamp, final_score, fear_index) VALUES (?, ?, ?, ?)",
        (raw_id, timestamp, score, fear),
    )


def test_panic_score_breakdown_reconciles_with_headline(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    recent = [
        (_iso(60), -0.28, 1.0),
        (_iso(90), -0.16, 0.0),
        (_iso(120), 0.18, 0.0),
        (_iso(180), 0.0, 0.0),
    ]
    for index, (timestamp, score, fear) in enumerate(recent, start=1):
        _insert_post(conn, index, timestamp, score, fear)
    # Prior-week baseline, outside the 24h window.
    _insert_post(conn, 50, _iso(60 * 24 * 2), 0.08)
    _insert_post(conn, 51, _iso(60 * 24 * 3), 0.04)
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index, volatility_24h) "
        "VALUES (?, 8, 5.2)",
        (_iso(30),),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "story.db"))

    response = client.get("/api/dashboard/panic-score")

    assert response.status_code == 200
    body = response.json()
    assert body["total_posts"] == 4
    assert body["bearish_posts"] == 2
    assert body["window_hours"] == 24
    assert body["as_of"] is not None
    assert body["fear_greed_index"] == 8
    assert body["fear_greed_as_of"] is not None
    assert [item["key"] for item in body["components"]] == [
        "bearish_share",
        "relative_shift",
        "negative_intensity",
        "market_fear",
        "fear_language",
    ]
    market_fear = next(c for c in body["components"] if c["key"] == "market_fear")
    assert market_fear["points"] == 23.0
    assert market_fear["available"] is True
    assert all(item["max_points"] > 0 for item in body["components"])
    assert abs(sum(item["points"] for item in body["components"]) - body["panic_score"]) < 0.35


def test_panic_score_marks_unavailable_market_input(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    _insert_post(conn, 1, _iso(60), -0.2)
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "story.db"))

    body = client.get("/api/dashboard/panic-score").json()

    market_fear = next(c for c in body["components"] if c["key"] == "market_fear")
    assert body["fear_greed_index"] is None
    assert market_fear["points"] == 0.0
    assert market_fear["available"] is False
    assert "unavailable" in market_fear["detail"].lower()


def test_panic_score_empty_window_has_no_fake_breakdown(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "story.db"))

    body = client.get("/api/dashboard/panic-score").json()

    assert body["sentiment_label"] == "No Data"
    assert body["components"] == []
    assert body["as_of"] is None


def test_summary_exposes_input_timestamps_and_as_of(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    sentiment_time = _iso(25)
    market_time = _iso(15)
    price_time = _iso(5)
    conn.execute(
        "INSERT INTO source_weights (source, weight, accuracy, sample_size, last_updated) "
        "VALUES ('reddit_bitcoin', 0.01, 0.52, 100, ?)",
        (sentiment_time,),
    )
    _insert_post(conn, 1, sentiment_time, -0.1)
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index, volatility_24h) VALUES (?, 8, 5.2)",
        (market_time,),
    )
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 44000)",
        (_iso(60 * 25),),
    )
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 45000)",
        (price_time,),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "story.db"))

    response = client.get("/api/dashboard/summary")

    assert response.status_code == 200
    body = response.json()
    assert body["sentiment_as_of"] == sentiment_time
    assert body["market_as_of"] == market_time
    assert body["price_as_of"] == price_time
    assert body["as_of"] == price_time
    assert body["fear_greed_index"] == 8
    assert body["volatility_24h"] == 5.2
    assert body["btc_change_24h"] is not None
    assert body["btc_change_24h"] > 0
    # Response timestamp remains the server time, distinct from observation time.
    assert body["timestamp"] != body["as_of"]


def test_summary_does_not_invent_freshness_on_empty_database(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "story.db"))

    body = client.get("/api/dashboard/summary").json()

    assert body["as_of"] is None
    assert body["sentiment_as_of"] is None
    assert body["market_as_of"] is None
    assert body["price_as_of"] is None
    assert body["fear_greed_index"] is None
    assert body["btc_price"] is None


def test_source_taxonomy_sql_matches_python():
    from crypto_sentiment_crawler.source_taxonomy import (
        is_market_reddit_source,
        sql_market_reddit_filter,
    )

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (source TEXT)")
    samples = [
        "reddit_bitcoin",
        "reddit_cryptomarkets",
        "reddit_ethereum",
        "reddit_solana",
        "REDDIT_BTC",
        "reddit_coinbase",
        "reddit_binance",
        "reddit_cryptoscams",
        "reddit_cryptotax",
        "reddit_bitcoinbeginners",
        "reddit_cryptocurrencymeta",
        "reddit_cryptotechnology",
        "reddit_ledgerwallet",
        "reddit_some_scam_reports",
        "reddit_kraken_support",
        "reddit_wallet_help",
        "reddit_ethdev",
        "reddit_bitcoinmining",
        "twitter_btc",
        "coindesk_rss",
        "",
    ]
    conn.executemany("INSERT INTO t (source) VALUES (?)", [(s,) for s in samples])
    sql = f"SELECT source FROM t WHERE {sql_market_reddit_filter('source')}"
    sql_matches = {row[0] for row in conn.execute(sql).fetchall()}
    py_matches = {s for s in samples if is_market_reddit_source(s)}
    assert sql_matches == py_matches
    assert "reddit_bitcoin" in sql_matches
    assert "reddit_coinbase" not in sql_matches
    assert "reddit_cryptoscams" not in sql_matches
    conn.close()


def test_panic_score_qwen3_calibration_and_support_exclusion(tmp_path, monkeypatch):
    path = tmp_path / "qwen_story.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute("ALTER TABLE user_sentiment_scores ADD COLUMN scoring_model TEXT")

    def _add(raw_id, source, timestamp, score, fear=0.0, model="qwen/qwen3-embedding-8b"):
        conn.execute(
            "INSERT INTO sentiment_raw (id, source, timestamp) VALUES (?, ?, ?)",
            (raw_id, source, timestamp),
        )
        conn.execute(
            "INSERT INTO user_sentiment_scores "
            "(raw_id, timestamp, final_score, fear_index, scoring_model) "
            "VALUES (?, ?, ?, ?, ?)",
            (raw_id, timestamp, score, fear, model),
        )

    # 14 prior days of steady Qwen3 baseline (~5 market posts/day, mean ~0.00).
    raw_id = 100
    for day_offset in range(2, 16):
        for j in range(5):
            raw_id += 1
            _add(raw_id, "reddit_bitcoin", _iso(60 * 24 * day_offset + j * 10), 0.01 - j * 0.005)
    # Pre-cutover MiniLM outlier inside 60d window must be ignored by Qwen3 baseline.
    raw_id += 1
    _add(raw_id, "reddit_bitcoin", _iso(60 * 24 * 20), -0.45, model="all-MiniLM-L6-v2")

    # Last 24h: 2 market posts (thin sample, low activity vs 5/day median), mild bearish Qwen3.
    _add(1, "reddit_bitcoin", _iso(60), -0.075, fear=0.0)
    _add(2, "reddit_cryptomarkets", _iso(90), -0.060, fear=0.0)
    # 3 non-market support/scam/tax posts with extreme negative scores (must be excluded).
    _add(3, "reddit_coinbase", _iso(70), -0.240, fear=1.0)
    _add(4, "reddit_cryptoscams", _iso(80), -0.220, fear=1.0)
    _add(5, "reddit_cryptotax", _iso(85), -0.210, fear=0.0)

    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index, volatility_24h) "
        "VALUES (?, 12, 4.1)",
        (_iso(30),),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(path))

    resp = client.get("/api/dashboard/panic-score")
    assert resp.status_code == 200
    body = resp.json()

    assert body["formula_version"] == "v2_qwen3_market"
    assert body["bearish_threshold"] == -0.05
    assert body["total_posts"] == 2
    assert body["bearish_posts"] == 2
    assert body["excluded_non_market_posts"] == 3
    assert body["baseline_window_days"] == 14
    assert body["baseline_daily_posts"] == 5.0
    assert body["activity_ratio"] == 0.4
    assert body["sample_confidence"] == "thin"
    assert body["crowd_regime"] == "acute_panic"
    assert abs(sum(c["points"] for c in body["components"]) - body["panic_score"]) < 0.35

    # Now switch FGI to 12 with neutral 24h scores -> quiet_fear (apathy) regime.
    conn = sqlite3.connect(path)
    conn.execute("UPDATE user_sentiment_scores SET final_score = -0.005 WHERE raw_id IN (1, 2)")
    conn.commit()
    conn.close()

    quiet_body = client.get("/api/dashboard/panic-score").json()
    assert quiet_body["panic_score"] < 40
    assert quiet_body["crowd_regime"] == "quiet_fear"
    assert quiet_body["crowd_regime_label"] == "Quiet Fear (Apathy)"


def test_panic_score_qwen3_60d_baseline_includes_post_cutover_untagged_rows(tmp_path, monkeypatch):
    path = tmp_path / "qwen_cutover.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute("ALTER TABLE user_sentiment_scores ADD COLUMN scoring_model TEXT")
    conn.execute("ALTER TABLE user_sentiment_scores ADD COLUMN created_at TEXT")

    def _add(raw_id, timestamp, score, model=None, created_at=None):
        conn.execute(
            "INSERT INTO sentiment_raw (id, source, timestamp) VALUES (?, 'reddit_bitcoin', ?)",
            (raw_id, timestamp),
        )
        conn.execute(
            "INSERT INTO user_sentiment_scores "
            "(raw_id, timestamp, final_score, fear_index, scoring_model, created_at) "
            "VALUES (?, ?, ?, 0.0, ?, ?)",
            (raw_id, timestamp, score, model, created_at),
        )

    rid = 100
    # 10 days of untagged post-cutover Qwen3 rows (5 posts/day).
    for day_offset in range(5, 15):
        ts_day = _iso(60 * 24 * day_offset)
        for j in range(5):
            rid += 1
            _add(rid, ts_day, -0.015, model=None, created_at=ts_day)

    # 2 days of explicitly tagged Qwen3 rows (5 posts/day).
    for day_offset in (2, 3):
        ts_day = _iso(60 * 24 * day_offset)
        for j in range(5):
            rid += 1
            _add(rid, ts_day, -0.010, model="qwen/qwen3-embedding-8b", created_at=ts_day)

    # Explicit MiniLM row inside 60d and pre-cutover untagged row must be excluded from sentiment.
    rid += 1
    _add(rid, _iso(60 * 24 * 20), -0.50, model="all-MiniLM-L6-v2", created_at=_iso(60 * 24 * 20))
    rid += 1
    _add(
        rid,
        "2026-07-01T12:00:00+00:00",
        -0.50,
        model=None,
        created_at="2026-07-01T12:00:00+00:00",
    )

    # Current 24h: only 2 quiet posts tagged Qwen3 vs 5/day median -> quiet_fear.
    _add(1, _iso(60), -0.005, model="qwen/qwen3-embedding-8b", created_at=_iso(60))
    _add(2, _iso(90), -0.008, model="qwen/qwen3-embedding-8b", created_at=_iso(90))
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index, volatility_24h) "
        "VALUES (?, 14, 3.8)",
        (_iso(30),),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(path))

    body = client.get("/api/dashboard/panic-score").json()
    assert body["formula_version"] == "v2_qwen3_market"
    assert body["baseline_window_days"] == 12
    assert body["baseline_daily_posts"] == 5.0
    assert body["activity_ratio"] == 0.4
    assert body["crowd_regime"] == "quiet_fear"
    assert body["crowd_regime_label"] == "Quiet Fear (Apathy)"
    # MiniLM (-0.50) must not contaminate the Qwen3 sentiment baseline.
    assert body["baseline_sentiment"] > -0.03
