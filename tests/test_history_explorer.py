"""Tests for the longer-range daily historical explorer endpoint."""

import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crypto_sentiment_crawler.dashboard import routes

app = FastAPI()
app.include_router(routes.router)
client = TestClient(app)

SCHEMA = """
CREATE TABLE user_sentiment_scores (
    id INTEGER PRIMARY KEY,
    timestamp TEXT,
    final_score REAL,
    scoring_model TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE price_data (
    timestamp TEXT,
    coin TEXT,
    price_usd REAL
);
CREATE TABLE confounders (
    timestamp TEXT,
    fear_greed_index INTEGER
);
"""


def _db(tmp_path):
    path = tmp_path / "history.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def _day(conn, offset: int) -> str:
    today = datetime.now(timezone.utc).date()
    return (today - timedelta(days=offset)).isoformat()


def _ts(day: str, hour: int = 12) -> str:
    return f"{day}T{hour:02d}:00:00+00:00"


def test_explorer_returns_exact_utc_window_and_daily_averages(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    day0 = _day(conn, 0)
    day1 = _day(conn, 1)
    day2 = _day(conn, 2)
    day3 = _day(conn, 3)
    day_outside = _day(conn, 10)

    # Two scored posts on day0 average to -0.05; one null score is ignored.
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, ?)",
        (_ts(day0, 0), -0.2),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, ?)",
        (_ts(day0, 23), 0.1),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, NULL)",
        (_ts(day0, 5),),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, ?)",
        (_ts(day2), 0.3),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, ?)",
        (_ts(day_outside), 0.9),
    )

    # BTC rows average; ETH rows are ignored.
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', ?)",
        (_ts(day0, 1), 100),
    )
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', ?)",
        (_ts(day0, 2), 110),
    )
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'ETH', ?)",
        (_ts(day0, 2), 9999),
    )
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', ?)",
        (_ts(day3), 120),
    )

    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index) VALUES (?, 20)",
        (_ts(day0, 1),),
    )
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index) VALUES (?, 30)",
        (_ts(day0, 2),),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    response = client.get("/api/dashboard/history/explorer?days=4")

    assert response.status_code == 200
    body = response.json()
    assert body["days"] == 4
    assert body["start_date"] == day3
    assert body["end_date"] == day0
    assert [row["date"] for row in body["data"]] == [day3, day2, day1, day0]

    by_day = {row["date"]: row for row in body["data"]}
    # Missing interior day is explicit, not fabricated zeroes.
    assert by_day[day1] == {
        "date": day1,
        "sentiment_score": None,
        "adjusted_sentiment_score": None,
        "btc_price": None,
        "fear_greed_index": None,
        "sample_count": 0,
        "legacy_sample_count": 0,
        "current_sample_count": 0,
    }
    assert by_day[day0]["sentiment_score"] == -0.05
    assert by_day[day0]["adjusted_sentiment_score"] == -0.05
    assert by_day[day0]["btc_price"] == 105.0
    assert by_day[day0]["fear_greed_index"] == 25
    assert by_day[day0]["sample_count"] == 2
    assert by_day[day0]["legacy_sample_count"] == 0
    assert by_day[day0]["current_sample_count"] == 2
    assert by_day[day2]["sentiment_score"] == 0.3
    assert by_day[day2]["adjusted_sentiment_score"] == 0.3
    assert by_day[day2]["btc_price"] is None
    assert by_day[day3]["btc_price"] == 120.0
    # Out-of-window rows must not leak into the response.
    assert all(row["sentiment_score"] != 0.9 for row in body["data"])

    adjustment = body["model_adjustment"]
    assert adjustment["method"] == "affine_mean_std"
    assert adjustment["experimental"] is True
    assert adjustment["cutover_at"] == "2026-07-25T14:49:03Z"
    assert adjustment["previous_model"] == "all-MiniLM-L6-v2"
    assert adjustment["current_model"] == "qwen/qwen3-embedding-8b"
    assert adjustment["slope"] == 0.54302
    assert adjustment["intercept"] == 0.04702
    assert adjustment["legacy_calibration_posts"] == 22648
    assert adjustment["current_calibration_posts"] == 10562
    assert adjustment["calibration_live_current_posts"] == 4
    assert "Frozen" in adjustment["calibration_note"]


def test_explorer_includes_utc_boundaries_and_preserves_zero_values(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    today = datetime.now(timezone.utc).date()
    start = (today - timedelta(days=2)).isoformat()
    end_exclusive = (today + timedelta(days=1)).isoformat()

    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, 0.0)",
        (f"{start}T00:00:00+00:00",),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, -0.1)",
        (f"{today.isoformat()}T23:59:59+00:00",),
    )
    # First instant after the exclusive upper bound must be excluded.
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score) VALUES (?, 0.9)",
        (f"{end_exclusive}T00:00:00+00:00",),
    )
    conn.execute(
        "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 100)",
        (f"{start}T00:00:00+00:00",),
    )
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index) VALUES (?, 0)",
        (f"{start}T00:00:00+00:00",),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    body = client.get("/api/dashboard/history/explorer?days=3").json()
    first = body["data"][0]
    today_row = body["data"][-1]

    assert first["date"] == start
    assert first["sentiment_score"] == 0.0
    assert first["sample_count"] == 1
    assert first["btc_price"] == 100.0
    assert first["fear_greed_index"] == 0
    assert today_row["date"] == today.isoformat()
    assert today_row["sentiment_score"] == -0.1
    assert today_row["sample_count"] == 1
    assert all(row["sentiment_score"] != 0.9 for row in body["data"])


def test_explorer_empty_database_returns_gap_rows(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    response = client.get("/api/dashboard/history/explorer?days=3")

    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 3
    assert all(
        row["sentiment_score"] is None
        and row["adjusted_sentiment_score"] is None
        and row["btc_price"] is None
        and row["fear_greed_index"] is None
        and row["sample_count"] == 0
        and row["legacy_sample_count"] == 0
        and row["current_sample_count"] == 0
        for row in data
    )


def test_explorer_aligns_legacy_scores_per_post_around_cutover(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    day = _day(conn, 0)
    # Same UTC day: one legacy-model row before cutover, two current rows.
    rows = [
        ("2026-07-25 14:49:02", -0.2),
        ("2026-07-25 14:49:03", 0.1),
        ("2026-07-25 20:00:00", 0.2),
    ]
    for index, (created_at, score) in enumerate(rows, start=1):
        conn.execute(
            "INSERT INTO user_sentiment_scores (timestamp, final_score, created_at) "
            "VALUES (?, ?, ?)",
            (f"{day}T12:00:00+00:00", score, created_at),
        )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    body = client.get("/api/dashboard/history/explorer?days=1").json()
    row = body["data"][0]

    assert row["sample_count"] == 3
    assert row["legacy_sample_count"] == 1
    assert row["current_sample_count"] == 2
    assert body["model_adjustment"]["calibration_live_current_posts"] == 2
    # Raw daily mean: (-0.2 + 0.1 + 0.2) / 3 = +0.0333.
    assert row["sentiment_score"] == 0.0333
    # Legacy row is transformed before averaging; cutover equality is current:
    # (clip(0.54302 * -0.2 + 0.04702) + 0.1 + 0.2) / 3 = 0.0795.
    assert row["adjusted_sentiment_score"] == 0.0795


def test_explorer_prefers_explicit_scoring_model_and_normalizes_timestamps(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    # A pre-cutover post re-scored by the legacy model after cutover stays legacy.
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(timestamp, final_score, created_at, scoring_model) VALUES (?, ?, ?, ?)",
        ("2026-07-20T12:00:00+00:00", 0.2, "2026-09-01 12:00:00", "all-MiniLM-L6-v2"),
    )
    # A pre-cutover post re-scored by the current model stays current.
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(timestamp, final_score, created_at, scoring_model) VALUES (?, ?, ?, ?)",
        ("2026-07-21T12:00:00+00:00", 0.2, "2026-07-20 12:00:00", "qwen/qwen3-embedding-8b"),
    )
    # ISO timestamps with timezone designators still compare chronologically.
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(timestamp, final_score, created_at, scoring_model) VALUES (?, ?, ?, ?)",
        ("2026-07-22T12:00:00+00:00", 0.2, "2026-07-25T14:49:02+00:00", None),
    )
    # Non-UTC offsets are normalized to UTC before comparison: 16:49:02+02:00
    # is 14:49:02 UTC (legacy), while 16:49:03+02:00 equals the cutover (current).
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(timestamp, final_score, created_at, scoring_model) VALUES (?, ?, ?, ?)",
        ("2026-07-23T12:00:00+00:00", 0.2, "2026-07-25T16:49:02+02:00", None),
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(timestamp, final_score, created_at, scoring_model) VALUES (?, ?, ?, ?)",
        ("2026-07-24T12:00:00+00:00", 0.2, "2026-07-25T16:49:03+02:00", None),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    body = client.get("/api/dashboard/history/explorer?days=365").json()
    by_date = {row["date"]: row for row in body["data"]}

    legacy_score = round(0.54302 * 0.2 + 0.04702, 4)
    assert by_date["2026-07-20"]["adjusted_sentiment_score"] == legacy_score
    assert by_date["2026-07-20"]["legacy_sample_count"] == 1
    assert by_date["2026-07-20"]["current_sample_count"] == 0
    assert by_date["2026-07-21"]["adjusted_sentiment_score"] == 0.2
    assert by_date["2026-07-21"]["legacy_sample_count"] == 0
    assert by_date["2026-07-21"]["current_sample_count"] == 1
    assert by_date["2026-07-22"]["adjusted_sentiment_score"] == legacy_score
    assert by_date["2026-07-22"]["legacy_sample_count"] == 1
    assert by_date["2026-07-23"]["adjusted_sentiment_score"] == legacy_score
    assert by_date["2026-07-23"]["legacy_sample_count"] == 1
    assert by_date["2026-07-24"]["adjusted_sentiment_score"] == 0.2
    assert by_date["2026-07-24"]["legacy_sample_count"] == 0
    assert by_date["2026-07-24"]["current_sample_count"] == 1
    assert body["model_adjustment"]["calibration_live_current_posts"] == 2


def test_explorer_excludes_unrecognized_explicit_model_from_current_counts(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    day = _day(conn, 0)
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(timestamp, final_score, scoring_model) VALUES (?, ?, ?)",
        (f"{day}T12:00:00+00:00", 0.2, "mystery/model"),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    body = client.get("/api/dashboard/history/explorer?days=1").json()
    row = body["data"][0]

    # Unknown explicit provenance is neither legacy nor the recognized current
    # model; leave its raw score unadjusted rather than misclassifying it.
    assert row["sample_count"] == 1
    assert row["legacy_sample_count"] == 0
    assert row["current_sample_count"] == 0
    assert row["sentiment_score"] == 0.2
    assert row["adjusted_sentiment_score"] == 0.2
    assert body["model_adjustment"]["calibration_live_current_posts"] == 0


def test_explorer_falls_back_before_scoring_model_column_migration(tmp_path):
    from crypto_sentiment_crawler.dashboard.queries import get_history_explorer

    path = tmp_path / "legacy-schema.db"
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE user_sentiment_scores (
            id INTEGER PRIMARY KEY,
            timestamp TEXT,
            final_score REAL,
            created_at TEXT
        );
        CREATE TABLE price_data (timestamp TEXT, coin TEXT, price_usd REAL);
        CREATE TABLE confounders (timestamp TEXT, fear_greed_index INTEGER);
        """
    )
    conn.execute(
        "INSERT INTO user_sentiment_scores VALUES (1, ?, ?, ?)",
        ("2026-07-20T12:00:00+00:00", 0.2, "2026-07-20 12:00:00"),
    )
    conn.commit()

    body = get_history_explorer(conn, 365)
    row = next(item for item in body["data"] if item["date"] == "2026-07-20")

    assert row["adjusted_sentiment_score"] == round(0.54302 * 0.2 + 0.04702, 4)
    assert row["legacy_sample_count"] == 1
    assert body["model_adjustment"]["calibration_live_current_posts"] == 0
    conn.close()


def test_explorer_range_validation(tmp_path, monkeypatch):
    conn = _db(tmp_path)
    conn.commit()
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(tmp_path / "history.db"))

    assert client.get("/api/dashboard/history/explorer").json()["days"] == 365
    assert client.get("/api/dashboard/history/explorer?days=730").status_code == 200
    assert client.get("/api/dashboard/history/explorer?days=731").status_code == 422
    assert client.get("/api/dashboard/history/explorer?days=0").status_code == 422


def test_explorer_ttl_cache_reuses_result_and_isolates_db_paths(tmp_path, monkeypatch):
    db_a = tmp_path / "a.db"
    db_b = tmp_path / "b.db"
    for path in (db_a, db_b):
        conn = sqlite3.connect(path)
        conn.executescript(SCHEMA)
        conn.commit()
        conn.close()

    calls: list[int] = []
    real_query = routes.get_history_explorer

    def counting_query(conn, days=365):
        calls.append(days)
        return real_query(conn, days)

    monkeypatch.setattr(routes, "get_history_explorer", counting_query)
    routes._history_explorer_cache.clear()

    monkeypatch.setattr(routes, "DB_PATH", str(db_a))
    assert client.get("/api/dashboard/history/explorer?days=30").status_code == 200
    assert client.get("/api/dashboard/history/explorer?days=30").status_code == 200
    assert calls == [30]

    # Different DB_PATH misses the cache and computes fresh results.
    monkeypatch.setattr(routes, "DB_PATH", str(db_b))
    assert client.get("/api/dashboard/history/explorer?days=30").status_code == 200
    assert calls == [30, 30]
