"""Offline unit tests for the TypeSafe Jev Decisions API sentiment scorer."""

import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from crypto_sentiment_crawler.dashboard.queries import get_reddit_panic_score
from crypto_sentiment_crawler.processing.jev_sentiment import (
    JevSentimentResult,
    OpenRouterJevSentimentScorer,
)
from crypto_sentiment_crawler.processing.user_sentiment import UserSentimentScorer


def _raw_post(title: str, content: str = "Detailed crypto market discussion.") -> dict:
    return {
        "author": "alice",
        "title": title,
        "content": content,
        "metadata": {
            "comments": [
                {"author": f"user-{i}", "body": f"Substantive human comment number {i}."}
                for i in range(4)
            ]
        },
    }


def _make_scorer(jev_scorer) -> tuple[UserSentimentScorer, MagicMock]:
    analyzer = MagicMock()
    analyzer.model_id = "qwen/qwen3-embedding-8b"
    analyzer.analyze_batch.side_effect = lambda texts, method: [
        {"score": -0.08} for _ in texts
    ]
    with patch(
        "crypto_sentiment_crawler.processing.semantic_sentiment.SemanticSentimentAnalyzer",
        return_value=analyzer,
    ):
        scorer = UserSentimentScorer(jev_scorer=jev_scorer)
    return scorer, analyzer


def test_jev_scorer_maps_probability_distribution_to_continuous_score() -> None:
    scorer = OpenRouterJevSentimentScorer(
        model="~typesafe/jev-latest", api_key="sk-test"
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "model": "typesafe/jev-1.16-20261216",
        "answers": {
            "is_market_relevant": {"type": "noul", "noul": 0.94},
            "sentiment": {
                "type": "score",
                "score": 1,
                "probabilities": {"0": 0.2, "1": 0.6, "2": 0.2, "3": 0.0, "4": 0.0},
                "confidence": 0.85,
            },
            "has_fear_signal": {"type": "noul", "noul": 0.72},
            "has_euphoria_signal": {"type": "noul", "noul": 0.04},
        },
        "usage": {"cost": 0.000012},
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.return_value = mock_resp

    with patch(
        "crypto_sentiment_crawler.processing.jev_sentiment.httpx.Client",
        return_value=mock_client,
    ):
        res = scorer.score_post("USDC coin going great", "Bear market sarcasm")

    # Expected tier = 0*0.2 + 1*0.6 + 2*0.2 = 1.0 -> (1.0 - 2.0) / 2.0 = -0.5
    assert res.sentiment_score == -0.5
    assert res.is_market_relevant is True
    assert res.market_relevance_prob == 0.94
    assert res.has_fear_signal is True
    assert res.fear_prob == 0.72
    assert res.has_euphoria_signal is False
    assert res.resolved_model == "typesafe/jev-1.16-20261216"
    assert res.cost_usd == 0.000012


def test_user_scorer_with_jev_skips_irrelevant_wallet_posts() -> None:
    jev = MagicMock()
    jev.score_post.return_value = JevSentimentResult(
        sentiment_score=-0.5,
        market_relevance_prob=0.08,
        is_market_relevant=False,
        fear_prob=0.1,
        euphoria_prob=0.01,
        has_fear_signal=False,
        has_euphoria_signal=False,
        confidence=0.95,
        resolved_model="typesafe/jev-1.16-20261216",
    )
    scorer, analyzer = _make_scorer(jev)

    res = scorer.score_post(
        _raw_post("Not enough ADA to migrate from SecondFi wallet to new wallet"),
        raw_id=10,
        timestamp="2026-12-21T12:00:00+00:00",
        source="reddit_cardano",
    )
    assert res is None
    analyzer.analyze_batch.assert_not_called()


def test_user_scorer_with_jev_records_resolved_model_and_signals() -> None:
    jev = MagicMock()
    jev.score_post.return_value = JevSentimentResult(
        sentiment_score=0.5,
        market_relevance_prob=0.98,
        is_market_relevant=True,
        fear_prob=0.05,
        euphoria_prob=0.62,
        has_fear_signal=False,
        has_euphoria_signal=True,
        confidence=1.0,
        resolved_model="typesafe/jev-1.16-20261216",
    )
    scorer, analyzer = _make_scorer(jev)

    res = scorer.score_post(
        _raw_post("Deposit insurance doesn't cover cyberattacks: ultimate BTC bull case"),
        raw_id=1,
        timestamp="2026-12-21T12:00:00+00:00",
        source="reddit_btc",
    )
    assert res is not None
    assert res.final_score == 0.5
    assert res.aggregation_method == "jev_decision"
    assert res.scoring_model == "typesafe/jev-1.16-20261216"
    assert res.euphoria_index == 0.62
    assert res.pos_count == 1
    assert res.neg_count == 0
    analyzer.analyze_batch.assert_not_called()


def test_user_scorer_falls_back_to_embeddings_on_jev_error() -> None:
    jev = MagicMock()
    jev.score_post.side_effect = RuntimeError("Decisions API timeout")
    scorer, analyzer = _make_scorer(jev)

    res = scorer.score_post(
        _raw_post("Bitcoin market outlook today"),
        raw_id=99,
        timestamp="2026-12-21T12:00:00+00:00",
        source="reddit_bitcoin",
    )
    assert res is not None
    assert res.aggregation_method == "title_weighted"
    assert res.scoring_model == "qwen/qwen3-embedding-8b"
    analyzer.analyze_batch.assert_called_once()


def test_panic_score_detects_jev_calibration_profile() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE sentiment_raw (id INTEGER PRIMARY KEY, source TEXT, timestamp TEXT);
        CREATE TABLE user_sentiment_scores (
            id INTEGER PRIMARY KEY,
            raw_id INTEGER,
            timestamp TEXT,
            final_score REAL,
            fear_index REAL DEFAULT 0,
            scoring_model TEXT,
            created_at TEXT
        );
        CREATE TABLE confounders (timestamp TEXT, fear_greed_index INTEGER, volatility_24h REAL);
        """
    )

    def _iso(hours_ago: float) -> str:
        return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()

    rid = 100
    for day_offset in range(2, 12):
        ts = _iso(day_offset * 24)
        for _ in range(5):
            rid += 1
            conn.execute(
                "INSERT INTO sentiment_raw (id, source, timestamp) VALUES (?, 'reddit_bitcoin', ?)",
                (rid, ts),
            )
            conn.execute(
                "INSERT INTO user_sentiment_scores "
                "(raw_id, timestamp, final_score, scoring_model, created_at) "
                "VALUES (?, ?, -0.01, 'qwen/qwen3-embedding-8b', ?)",
                (rid, ts, ts),
            )

    for idx, (sc, fear) in enumerate([(-0.5, 0.8), (0.5, 0.0)], start=1):
        ts = _iso(idx)
        conn.execute(
            "INSERT INTO sentiment_raw (id, source, timestamp) VALUES (?, 'reddit_bitcoin', ?)",
            (idx, ts),
        )
        conn.execute(
            "INSERT INTO user_sentiment_scores "
            "(raw_id, timestamp, final_score, fear_index, scoring_model, created_at) "
            "VALUES (?, ?, ?, ?, 'typesafe/jev-1.16-20261216', ?)",
            (idx, ts, sc, fear, ts),
        )
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index, volatility_24h) VALUES (?, 14, 3.8)",
        (_iso(0.5),),
    )

    body = get_reddit_panic_score(conn)
    assert body["bearish_threshold"] == -0.25
    assert body["total_posts"] == 2
    assert body["bearish_posts"] == 1
    assert body["bullish_posts"] == 1
    assert body["baseline_daily_posts"] == 5.0
    assert body["activity_ratio"] == 0.4
    assert body["baseline_sentiment"] is None
    conn.close()
