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
