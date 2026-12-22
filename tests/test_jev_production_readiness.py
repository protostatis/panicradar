"""Tests for Phase 1 Jev production readiness, backfill CLI, and causal study."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import numpy as np

from crypto_sentiment_crawler.dashboard.queries import get_history_explorer
from crypto_sentiment_crawler.maintenance.deployment_checks import (
    DeploymentCheckError,
    check_jev,
)
from crypto_sentiment_crawler.model_provenance import (
    is_jev_model,
    is_known_sentiment_model,
)
from crypto_sentiment_crawler.processing.jev_sentiment import JevSentimentResult


def test_model_provenance_recognizes_jev_models() -> None:
    assert is_jev_model("typesafe/jev-1.16-20261216") is True
    assert is_jev_model("~typesafe/jev-latest") is True
    assert is_jev_model("qwen/qwen3-embedding-8b") is False
    assert is_known_sentiment_model("typesafe/jev-1.16-20261216") is True
    assert is_known_sentiment_model("qwen/qwen3-embedding-8b") is True
    assert is_known_sentiment_model("all-MiniLM-L6-v2") is True
    assert is_known_sentiment_model("unknown/model") is False


def test_check_jev_canary_validates_resolved_prefix_and_bounds(monkeypatch) -> None:
    from crypto_sentiment_crawler import config

    monkeypatch.setattr(config.settings, "openrouter_api_key", "sk-test")
    monkeypatch.setattr(config.settings, "jev_sentiment_model", "~typesafe/jev-latest")

    good_res = JevSentimentResult(
        sentiment_score=0.5,
        market_relevance_prob=0.95,
        is_market_relevant=True,
        fear_prob=0.05,
        euphoria_prob=0.2,
        has_fear_signal=False,
        has_euphoria_signal=False,
        confidence=0.9,
        resolved_model="typesafe/jev-1.16-20261216",
        cost_usd=0.000012,
    )
    mock_scorer = MagicMock()
    mock_scorer.score_post.return_value = good_res

    with patch(
        "crypto_sentiment_crawler.processing.jev_sentiment.OpenRouterJevSentimentScorer",
        return_value=mock_scorer,
    ):
        out = check_jev(expected_prefix="typesafe/jev")

    assert out["resolved_model"] == "typesafe/jev-1.16-20261216"
    assert out["sentiment_score"] == 0.5

    bad_res = JevSentimentResult(
        sentiment_score=0.5,
        market_relevance_prob=0.95,
        is_market_relevant=True,
        fear_prob=0.05,
        euphoria_prob=0.2,
        has_fear_signal=False,
        has_euphoria_signal=False,
        confidence=0.9,
        resolved_model="other/wrong-model",
    )
    mock_scorer.score_post.return_value = bad_res
    with patch(
        "crypto_sentiment_crawler.processing.jev_sentiment.OpenRouterJevSentimentScorer",
        return_value=mock_scorer,
    ):
        try:
            check_jev(expected_prefix="typesafe/jev")
            raise AssertionError("Expected DeploymentCheckError")
        except DeploymentCheckError as exc:
            assert "Expected resolved Jev model prefix" in str(exc)


def test_history_explorer_counts_jev_rows_as_current_without_minilm_adjustment() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE user_sentiment_scores (
            id INTEGER PRIMARY KEY,
            timestamp TEXT,
            final_score REAL,
            scoring_model TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE price_data (timestamp TEXT, coin TEXT, price_usd REAL);
        CREATE TABLE confounders (timestamp TEXT, fear_greed_index INTEGER);
        """
    )
    today = datetime.now(timezone.utc).date().isoformat()
    ts = f"{today}T12:00:00+00:00"
    conn.execute(
        "INSERT INTO user_sentiment_scores (timestamp, final_score, scoring_model, created_at) "
        "VALUES (?, 0.45, 'typesafe/jev-1.16-20261216', ?)",
        (ts, ts),
    )
    res = get_history_explorer(conn, days=2)
    today_row = next(r for r in res["data"] if r["date"] == today)
    assert today_row["sample_count"] == 1
    assert today_row["legacy_sample_count"] == 0
    assert today_row["current_sample_count"] == 1
    # Must NOT have MiniLM->Qwen3 affine adjustment applied.
    assert today_row["sentiment_score"] == 0.45
    assert today_row["adjusted_sentiment_score"] == 0.45
    assert res["model_adjustment"]["active_model"] == "typesafe/jev-1.16-20261216"
    conn.close()


def test_history_explorer_excludes_non_market_legacy_subreddits() -> None:
    from crypto_sentiment_crawler.dashboard.queries import get_history_explorer

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE sentiment_raw (id INTEGER PRIMARY KEY, source TEXT, timestamp TEXT);
        CREATE TABLE user_sentiment_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_id INTEGER,
            timestamp TEXT,
            final_score REAL,
            scoring_model TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE price_data (timestamp TEXT, coin TEXT, price_usd REAL);
        CREATE TABLE confounders (timestamp TEXT, fear_greed_index INTEGER);
        """
    )
    day = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    ts = f"{day}T12:00:00+00:00"
    conn.execute("INSERT INTO sentiment_raw VALUES (1, 'reddit_bitcoin', ?)", (ts,))
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(raw_id, timestamp, final_score, scoring_model, created_at) "
        "VALUES (1, ?, 0.40, 'typesafe/jev-1.16-20261216', ?)",
        (ts, ts),
    )
    # Non-market support/scam row on legacy MiniLM must be excluded from History Explorer.
    conn.execute("INSERT INTO sentiment_raw VALUES (2, 'reddit_cryptoscams', ?)", (ts,))
    conn.execute(
        "INSERT INTO user_sentiment_scores "
        "(raw_id, timestamp, final_score, scoring_model, created_at) "
        "VALUES (2, ?, -0.90, 'all-MiniLM-L6-v2', '2026-03-01 00:00:00')",
        (ts,),
    )
    res = get_history_explorer(conn, days=3)
    row = next(r for r in res["data"] if r["date"] == day)
    assert row["sample_count"] == 1
    assert row["legacy_sample_count"] == 0
    assert row["current_sample_count"] == 1
    assert row["sentiment_score"] == 0.40
    assert res["model_adjustment"]["active_model"] == "typesafe/jev-1.16-20261216"
    conn.close()


def test_panic_score_jev_formula_version_and_model_provenance() -> None:
    from crypto_sentiment_crawler.dashboard.queries import (
        PANIC_SCORE_FORMULA_VERSION_JEV,
        get_reddit_panic_score,
        record_panic_score_snapshot,
    )

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE sentiment_raw (id INTEGER PRIMARY KEY, source TEXT, timestamp TEXT);
        CREATE TABLE user_sentiment_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_id INTEGER,
            timestamp TEXT,
            final_score REAL,
            fear_index REAL DEFAULT 0,
            euphoria_index REAL DEFAULT 0,
            scoring_model TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE confounders (timestamp TEXT, fear_greed_index INTEGER);
        """
    )
    now = datetime.now(timezone.utc)
    ts = (now - timedelta(hours=1)).isoformat()
    conn.execute("INSERT INTO confounders VALUES (?, 15)", (ts,))
    for idx, (score, fear) in enumerate([(-0.45, 0.8), (-0.35, 0.0), (0.30, 0.0)], start=1):
        conn.execute(
            "INSERT INTO sentiment_raw VALUES (?, 'reddit_bitcoin', ?)", (idx, ts)
        )
        conn.execute(
            "INSERT INTO user_sentiment_scores "
            "(raw_id, timestamp, final_score, fear_index, scoring_model, created_at) "
            "VALUES (?, ?, ?, ?, 'typesafe/jev-1.16-20261216', ?)",
            (idx, ts, score, fear, ts),
        )

    # Stale Qwen3 snapshot from 24h ago must NOT produce a cross-model 24h delta.
    record_panic_score_snapshot(
        conn,
        {
            "panic_score": 25.0,
            "sentiment_label": "Moderate",
            "total_posts": 20,
            "formula_version": "v2_qwen3_market",
        },
        now=now - timedelta(hours=24),
    )

    res = get_reddit_panic_score(conn)
    assert res["formula_version"] == PANIC_SCORE_FORMULA_VERSION_JEV
    assert res["scoring_model"] == "typesafe/jev-1.16-20261216"
    assert res["bearish_threshold"] == -0.25
    assert res["panic_score_24h_ago"] is None
    fear_comp = next(c for c in res["components"] if c["key"] == "fear_language")
    assert "fear/capitulation signals" in fear_comp["detail"]
    conn.close()


def test_shadow_backfill_and_causal_study_end_to_end(tmp_path) -> None:
    from scripts.backfill_jev_scores import run_backfill
    from scripts.run_jev_causal_study import render_markdown, run_study

    db_path = tmp_path / "paired.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE sentiment_raw (
            id INTEGER PRIMARY KEY,
            source TEXT,
            timestamp TEXT,
            raw_data TEXT
        );
        CREATE TABLE user_sentiment_scores (
            id INTEGER PRIMARY KEY,
            raw_id INTEGER,
            timestamp TEXT,
            title_score REAL,
            body_score REAL,
            final_score REAL,
            aggregation_method TEXT,
            scoring_model TEXT,
            fear_index REAL DEFAULT 0,
            euphoria_index REAL DEFAULT 0,
            pos_count INTEGER DEFAULT 0,
            neg_count INTEGER DEFAULT 0,
            neu_count INTEGER DEFAULT 0
        );
        CREATE TABLE price_data (timestamp TEXT, coin TEXT, price_usd REAL);
        CREATE TABLE confounders (
            timestamp TEXT,
            fear_greed_index INTEGER,
            vix_level REAL,
            dxy_value REAL,
            sp500_price REAL,
            volatility_24h REAL,
            btc_trend_7d REAL
        );
        """
    )

    rng = np.random.default_rng(7)
    base = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)
    price = 60000.0
    rid = 0
    for day_i in range(45):
        dt = base + timedelta(days=day_i)
        ts = dt.isoformat()
        price *= 1.0 + float(rng.normal(0.0, 0.02))
        conn.execute(
            "INSERT INTO price_data (timestamp, coin, price_usd) VALUES (?, 'BTC', ?)",
            (ts, price),
        )
        conn.execute(
            "INSERT INTO confounders "
            "(timestamp, fear_greed_index, vix_level, dxy_value, sp500_price, "
            "volatility_24h, btc_trend_7d) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ts, 40 + (day_i % 30), 18.0, 102.0, 5600.0, 3.2, float(rng.normal(0, 2))),
        )
        for j in range(2):
            rid += 1
            raw = json.dumps(
                {"title": f"BTC update day {day_i} post {j}", "content": "Market note"}
            )
            conn.execute(
                "INSERT INTO sentiment_raw (id, source, timestamp, raw_data) "
                "VALUES (?, 'reddit_bitcoin', ?, ?)",
                (rid, ts, raw),
            )
            conn.execute(
                "INSERT INTO user_sentiment_scores "
                "(raw_id, timestamp, final_score, scoring_model) VALUES (?, ?, ?, ?)",
                (rid, ts, float(rng.normal(-0.01, 0.05)), "qwen/qwen3-embedding-8b"),
            )
    conn.commit()
    conn.close()

    # Fake Jev scorer (deterministic offline, non-periodic noise for VAR/Granger)
    fake_jev = MagicMock()
    jev_rng = np.random.default_rng(123)

    def _fake_score(title: str, content: str, source: str = "") -> JevSentimentResult:
        s = float(np.clip(jev_rng.normal(0.0, 0.35), -0.95, 0.95))
        return JevSentimentResult(
            sentiment_score=s,
            market_relevance_prob=0.92,
            is_market_relevant=True,
            fear_prob=float(np.clip(-s if s < 0 else 0.05, 0.0, 1.0)),
            euphoria_prob=float(np.clip(s if s > 0 else 0.05, 0.0, 1.0)),
            has_fear_signal=s < -0.25,
            has_euphoria_signal=s > 0.25,
            confidence=0.9,
            resolved_model="typesafe/jev-1.16-20261216",
            cost_usd=0.000015,
        )

    fake_jev.score_post.side_effect = _fake_score

    summary = run_backfill(
        db_path=str(db_path),
        scorer=fake_jev,
        mode="shadow",
        shadow_table="jev_shadow_scores",
        start_str="2026-07-26",
        workers=2,
        commit_every=25,
    )
    assert summary["scored"] == 90
    assert summary["errors"] == 0

    # Second run must be idempotent (0 new candidates).
    summary2 = run_backfill(
        db_path=str(db_path),
        scorer=fake_jev,
        mode="shadow",
        shadow_table="jev_shadow_scores",
        start_str="2026-07-26",
        workers=2,
    )
    assert summary2["candidates"] == 0

    study = run_study(str(db_path), shadow_table="jev_shadow_scores", start_date="2026-07-26")
    assert study["metadata"]["total_paired_market_posts"] == 90
    assert study["jev_panic_calibration"]["days"] == 31
    md = render_markdown(study)
    assert "Paired Causal Study" in md
    assert "Collider F&G Excluded" in md
