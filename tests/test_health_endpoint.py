"""Tests for the pipeline health endpoint."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from crypto_sentiment_crawler.dashboard.routes import router

app = FastAPI()
app.include_router(router)

client = TestClient(app)


def _ts(minutes_ago: int = 0) -> str:
    """Build an ISO timestamp N minutes ago (timezone-aware)."""
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


def _insert_sentiment(
    conn: sqlite3.Connection,
    source: str = "reddit_crypto",
    minutes_ago: int = 1,
    raw_minutes_ago: int | None = None,
    score: float = 0.5,
) -> int:
    """Insert a raw row and a linked user_sentiment_scores row."""
    raw_id = conn.execute(
        "INSERT INTO sentiment_raw (source, timestamp, raw_data) VALUES (?, ?, '{}')",
        (source, _ts(minutes_ago if raw_minutes_ago is None else raw_minutes_ago)),
    ).lastrowid
    conn.execute(
        "INSERT INTO user_sentiment_scores (raw_id, timestamp, final_score) "
        "VALUES (?, ?, ?)",
        (raw_id, _ts(minutes_ago), score),
    )
    return raw_id


@pytest.fixture
def temp_db(tmp_path: Path) -> str:
    """Create a temporary database with required tables."""
    db_path = tmp_path / "test_sentiment.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS price_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            coin TEXT NOT NULL,
            price_usd REAL,
            volume_24h REAL,
            market_cap REAL,
            source TEXT
        );

        CREATE TABLE IF NOT EXISTS user_sentiment_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_id INTEGER,
            timestamp TEXT,
            final_score REAL,
            fear_index REAL,
            euphoria_index REAL,
            activity_level REAL,
            pos_count INTEGER,
            neg_count INTEGER,
            neu_count INTEGER
        );

        CREATE TABLE IF NOT EXISTS sentiment_raw (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT,
            timestamp TEXT,
            raw_data TEXT,
            content_hash TEXT
        );
    """)
    conn.close()
    return str(db_path)


@pytest.fixture
def temp_state(tmp_path: Path) -> str:
    """Create a temporary orchestrator state file with a recent belief update."""
    state_path = tmp_path / "orchestrator_state.json"
    state = {
        "last_belief_update": _ts(2),  # 2 minutes ago
        "beliefs": {},
        "baseline_informativeness": 0.5,
        "total_crawls": 10,
    }
    state_path.write_text(json.dumps(state))
    return str(state_path)


@pytest.fixture
def temp_state_stale(tmp_path: Path) -> str:
    """Create a temporary orchestrator state file with an old belief update (3h ago -> critical)."""
    state_path = tmp_path / "orchestrator_state.json"
    state = {
        "last_belief_update": _ts(180),  # 3 hours ago
        "beliefs": {},
        "baseline_informativeness": 0.5,
        "total_crawls": 10,
    }
    state_path.write_text(json.dumps(state))
    return str(state_path)


class TestHealthEndpoint:
    """Test the GET /api/ops/health endpoint."""

    def test_healthy_all_checks_pass(self, temp_db, temp_state, monkeypatch):
        """All checks pass with recent data."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        conn = sqlite3.connect(temp_db)
        # Recent BTC price (2 min ago)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        # Recent Reddit sentiment score (1 min ago) linked to an active source
        _insert_sentiment(conn, "reddit_crypto", 1)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["checks"]["price_freshness"]["status"] == "ok"
        assert data["checks"]["sentiment_freshness"]["status"] == "ok"
        assert data["checks"]["reddit_sentiment_freshness"]["status"] == "ok"
        assert data["checks"]["belief_update"]["status"] == "ok"
        assert data["checks"]["active_sources"]["status"] == "ok"
        assert data["checks"]["active_sources"]["count"] == 1

    def test_degraded_stale_price(self, temp_db, temp_state, monkeypatch):
        """Price data older than 10 min but less than 30 min → degraded."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        conn = sqlite3.connect(temp_db)
        # Stale BTC price (15 min ago → degraded)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(15),),
        )
        # Fresh sentiment
        _insert_sentiment(conn, "reddit_crypto", 1)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["checks"]["price_freshness"]["status"] == "degraded"
        # Other checks should be ok
        assert data["checks"]["sentiment_freshness"]["status"] == "ok"
        assert data["checks"]["belief_update"]["status"] == "ok"

    def test_unhealthy_critical_price(self, temp_db, temp_state, monkeypatch):
        """Price data older than 30 min → unhealthy → 503."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        conn = sqlite3.connect(temp_db)
        # Very stale BTC price (45 min ago → critical)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(45),),
        )
        # Fresh everything else
        _insert_sentiment(conn, "reddit_crypto", 1)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 503
        # FastAPI wraps 503 detail
        detail = resp.json()["detail"]
        assert detail["status"] == "unhealthy"
        assert detail["checks"]["price_freshness"]["status"] == "critical"

    def test_unhealthy_stale_beliefs(self, temp_db, temp_state_stale, monkeypatch):
        """Belief update older than 2 hours → unhealthy → 503."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state_stale
        )

        conn = sqlite3.connect(temp_db)
        # Fresh data
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        _insert_sentiment(conn, "reddit_crypto", 1)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert detail["status"] == "unhealthy"
        assert detail["checks"]["belief_update"]["status"] == "critical"

    def test_no_active_sources(self, temp_db, temp_state, monkeypatch):
        """No sources active in 24h → degraded (not unhealthy)."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        conn = sqlite3.connect(temp_db)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        # Scored Reddit sentiment is fresh, but its raw post is older than 24h,
        # so no source is active in the active_sources window.
        _insert_sentiment(conn, "reddit_crypto", 1, raw_minutes_ago=25 * 60)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["checks"]["reddit_sentiment_freshness"]["status"] == "ok"
        assert data["checks"]["active_sources"]["status"] == "degraded"
        assert data["checks"]["active_sources"]["count"] == 0

    def test_stale_reddit_sentiment_despite_fresh_other_sentiment(
        self, temp_db, temp_state, monkeypatch
    ):
        """Fresh non-Reddit sentiment must not mask a broken panic-score feed."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        conn = sqlite3.connect(temp_db)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        _insert_sentiment(conn, "stocktwits_btc", 1)
        _insert_sentiment(conn, "reddit_crypto", 13 * 60)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert detail["status"] == "unhealthy"
        assert detail["checks"]["sentiment_freshness"]["status"] == "ok"
        assert detail["checks"]["reddit_sentiment_freshness"]["status"] == "critical"

    def test_recently_scored_older_reddit_thread_is_healthy(
        self, tmp_path, temp_state, monkeypatch
    ):
        """Freshness uses created_at (ingestion time) when present, not post publication time."""
        db_path = tmp_path / "test_created_at.db"
        conn = sqlite3.connect(str(db_path))
        conn.executescript(
            """
            CREATE TABLE price_data (timestamp TEXT, coin TEXT, price_usd REAL);
            CREATE TABLE sentiment_raw (
                id INTEGER PRIMARY KEY, source TEXT, timestamp TEXT, raw_data TEXT
            );
            CREATE TABLE user_sentiment_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                raw_id INTEGER,
                timestamp TEXT,
                final_score REAL,
                created_at TEXT
            );
            """
        )
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        # Thread posted 5 hours ago, but crawled and scored 4 minutes ago.
        old_post_ts = _ts(5 * 60)
        scored_at_sql = (datetime.now(timezone.utc) - timedelta(minutes=4)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        raw_id = conn.execute(
            "INSERT INTO sentiment_raw (source, timestamp, raw_data) "
            "VALUES ('reddit_bitcoin', ?, '{}')",
            (old_post_ts,),
        ).lastrowid
        conn.execute(
            "INSERT INTO user_sentiment_scores (raw_id, timestamp, final_score, created_at) "
            "VALUES (?, ?, -0.35, ?)",
            (raw_id, old_post_ts, scored_at_sql),
        )
        conn.commit()
        conn.close()

        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", str(db_path)
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        resp = client.get("/api/ops/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["checks"]["sentiment_freshness"]["status"] == "ok"
        assert data["checks"]["reddit_sentiment_freshness"]["status"] == "ok"
        assert data["checks"]["reddit_sentiment_freshness"]["age_seconds"] < 600

    def test_reddit_sentiment_degraded_between_3h_and_12h(
        self, temp_db, temp_state, monkeypatch
    ):
        """Reddit sentiment 4h old is degraded (200), not critical (503)."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )
        conn = sqlite3.connect(temp_db)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        _insert_sentiment(conn, "reddit_bitcoin", 4 * 60)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["checks"]["sentiment_freshness"]["status"] == "degraded"
        assert data["checks"]["reddit_sentiment_freshness"]["status"] == "degraded"

    def test_missing_reddit_sentiment_returns_unhealthy(
        self, temp_db, temp_state, monkeypatch
    ):
        """No joined Reddit score rows means the 24h panic score has no data."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )

        conn = sqlite3.connect(temp_db)
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', 50000)",
            (_ts(2),),
        )
        _insert_sentiment(conn, "stocktwits_btc", 1)
        conn.commit()
        conn.close()

        resp = client.get("/api/ops/health")
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert detail["status"] == "unhealthy"
        assert detail["checks"]["reddit_sentiment_freshness"]["status"] == "critical"
        assert detail["checks"]["reddit_sentiment_freshness"]["age_seconds"] is None

    def test_empty_database_returns_unhealthy(self, temp_db, temp_state, monkeypatch):
        """Empty database → unhealthy → 503."""
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.DB_PATH", temp_db
        )
        monkeypatch.setattr(
            "crypto_sentiment_crawler.dashboard.routes.STATE_PATH", temp_state
        )
        # Empty DB — no data inserted
        resp = client.get("/api/ops/health")
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert detail["status"] == "unhealthy"
        assert detail["checks"]["price_freshness"]["status"] == "critical"
        assert detail["checks"]["sentiment_freshness"]["status"] == "critical"
