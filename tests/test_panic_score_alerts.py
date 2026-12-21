"""Tests for Panic Score snapshots, 24h deltas, and High Panic (>= 60) alert crossing."""

import sqlite3
from datetime import datetime, timedelta, timezone

from crypto_sentiment_crawler.dashboard.queries import (
    get_latest_panic_score_snapshot,
    get_panic_score_24h_comparison,
    record_panic_score_snapshot,
)
from crypto_sentiment_crawler.signals.models import SignalType
from crypto_sentiment_crawler.signals.service import SignalService


def _open_mem_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


def test_record_panic_score_snapshot_throttles_and_skips_empty():
    conn = _open_mem_db()
    t0 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)

    # Empty sample is never persisted.
    assert (
        record_panic_score_snapshot(
            conn,
            {"panic_score": 0, "sentiment_label": "No Data", "total_posts": 0},
            now=t0,
        )
        is False
    )

    # First valid snapshot writes.
    assert (
        record_panic_score_snapshot(
            conn,
            {
                "panic_score": 54.2,
                "sentiment_label": "Elevated",
                "total_posts": 42,
                "avg_sentiment": -0.08,
                "fear_greed_index": 24,
            },
            now=t0,
        )
        is True
    )

    # Second snapshot inside 30-minute throttle window is skipped.
    assert (
        record_panic_score_snapshot(
            conn,
            {
                "panic_score": 55.0,
                "sentiment_label": "Elevated",
                "total_posts": 45,
            },
            now=t0 + timedelta(minutes=15),
        )
        is False
    )

    # Snapshot after 30 minutes is persisted.
    assert (
        record_panic_score_snapshot(
            conn,
            {
                "panic_score": 61.5,
                "sentiment_label": "High Panic",
                "total_posts": 50,
            },
            now=t0 + timedelta(minutes=31),
        )
        is True
    )

    latest = get_latest_panic_score_snapshot(conn)
    assert latest is not None
    assert latest["panic_score"] == 61.5
    assert latest["sentiment_label"] == "High Panic"
    conn.close()


def test_panic_score_24h_comparison_handles_legacy_db_and_selects_closest_snapshot():
    conn = _open_mem_db()
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

    # Legacy DB without panic_score_snapshots returns explicit Nones safely.
    assert get_panic_score_24h_comparison(conn, 64.0, now=now) == {
        "panic_score_24h_ago": None,
        "panic_score_24h_delta": None,
        "previous_sentiment_label": None,
    }

    # Insert three snapshots: 29h ago, 23.5h ago (closest to 24h), and 2h ago (outside window).
    for hours_ago, score, label in [
        (29, 48.0, "Elevated"),
        (23.5, 57.8, "Elevated"),
        (2, 62.0, "High Panic"),
    ]:
        record_panic_score_snapshot(
            conn,
            {"panic_score": score, "sentiment_label": label, "total_posts": 30},
            min_interval_minutes=0,
            now=now - timedelta(hours=hours_ago),
        )

    comp = get_panic_score_24h_comparison(conn, 64.0, now=now)
    assert comp == {
        "panic_score_24h_ago": 57.8,
        "panic_score_24h_delta": 6.2,
        "previous_sentiment_label": "Elevated",
    }
    conn.close()


def test_high_panic_regime_crossing_trigger_and_cooldown(tmp_path, monkeypatch):
    db_path = tmp_path / "panic.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    t0 = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    # Seed prior snapshot below 60.
    record_panic_score_snapshot(
        conn,
        {"panic_score": 55.0, "sentiment_label": "Elevated", "total_posts": 25},
        now=t0 - timedelta(hours=1),
    )
    conn.close()

    service = SignalService(db_path=str(db_path), check_interval_minutes=30)

    # 1. Low post count (< 10) suppresses alert even if score >= 60.
    monkeypatch.setattr(
        "crypto_sentiment_crawler.signals.service.get_reddit_panic_score",
        lambda _conn: {
            "panic_score": 68.0,
            "sentiment_label": "High Panic",
            "total_posts": 5,
            "avg_sentiment": -0.25,
            "fear_greed_index": 15,
        },
    )
    assert service.check_panic_regime_crossing(now=t0) is None

    # Reset latest snapshot back below 60 to test a real crossing with sufficient posts.
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("DELETE FROM panic_score_snapshots")
    record_panic_score_snapshot(
        conn,
        {"panic_score": 55.0, "sentiment_label": "Elevated", "total_posts": 25},
        now=t0 - timedelta(hours=1),
    )
    conn.close()

    # 2. Genuine <60 -> >=60 crossing fires HIGH_PANIC signal.
    monkeypatch.setattr(
        "crypto_sentiment_crawler.signals.service.get_reddit_panic_score",
        lambda _conn: {
            "panic_score": 64.5,
            "sentiment_label": "High Panic",
            "total_posts": 40,
            "avg_sentiment": -0.22,
            "fear_greed_index": 18,
        },
    )
    sig = service.check_panic_regime_crossing(now=t0)
    assert sig is not None
    assert sig.signal_type == SignalType.HIGH_PANIC
    assert "64.5/100" in sig.description
    formatted = sig.format_alert()
    assert "HIGH PANIC REGIME CROSSING" in formatted
    assert "not financial advice" in formatted

    # 3. Staying >= 60 on next cycle does NOT re-trigger.
    assert service.check_panic_regime_crossing(now=t0 + timedelta(minutes=35)) is None

    # 4. Dropping below 60 then crossing again within 6h cooldown is suppressed.
    monkeypatch.setattr(
        "crypto_sentiment_crawler.signals.service.get_reddit_panic_score",
        lambda _conn: {
            "panic_score": 52.0,
            "sentiment_label": "Elevated",
            "total_posts": 40,
            "avg_sentiment": -0.1,
            "fear_greed_index": 25,
        },
    )
    assert service.check_panic_regime_crossing(now=t0 + timedelta(hours=2)) is None

    monkeypatch.setattr(
        "crypto_sentiment_crawler.signals.service.get_reddit_panic_score",
        lambda _conn: {
            "panic_score": 63.0,
            "sentiment_label": "High Panic",
            "total_posts": 40,
            "avg_sentiment": -0.2,
            "fear_greed_index": 19,
        },
    )
    assert service.check_panic_regime_crossing(now=t0 + timedelta(hours=3)) is None


def test_formula_version_rollover_suppresses_false_crossing_and_delta(tmp_path, monkeypatch):
    db_path = tmp_path / "rollover.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    t0 = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

    # Seed a legacy v1 snapshot below 60 (including 24h ago).
    record_panic_score_snapshot(
        conn,
        {
            "panic_score": 30.0,
            "sentiment_label": "Moderate",
            "total_posts": 30,
            "formula_version": "v1_legacy",
        },
        min_interval_minutes=0,
        now=t0 - timedelta(hours=24),
    )

    # Comparing a v2 reading against v1 snapshots must return explicit Nones.
    assert get_panic_score_24h_comparison(
        conn, 65.0, now=t0, formula_version="v2_qwen3_market"
    ) == {
        "panic_score_24h_ago": None,
        "panic_score_24h_delta": None,
        "previous_sentiment_label": None,
    }
    assert (
        get_latest_panic_score_snapshot(conn, formula_version="v2_qwen3_market")
        is None
    )
    conn.close()

    # First v2 reading >= 60 after a v1 reading < 60 must NOT emit a false alert.
    service = SignalService(db_path=str(db_path), check_interval_minutes=30)
    monkeypatch.setattr(
        "crypto_sentiment_crawler.signals.service.get_reddit_panic_score",
        lambda _conn: {
            "panic_score": 65.0,
            "sentiment_label": "High Panic",
            "total_posts": 40,
            "avg_sentiment": -0.06,
            "fear_greed_index": 15,
            "formula_version": "v2_qwen3_market",
        },
    )
    assert service.check_panic_regime_crossing(now=t0) is None
