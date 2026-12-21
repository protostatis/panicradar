"""Offline tests for the optional OpenRouter LLM structured sentiment scorer."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from crypto_sentiment_crawler.dashboard.queries import get_reddit_panic_score
from crypto_sentiment_crawler.processing.llm_sentiment import (
    LLMSentimentResult,
    OpenRouterLLMSentimentScorer,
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


def _make_scorer(llm_scorer) -> tuple[UserSentimentScorer, MagicMock]:
    analyzer = MagicMock()
    analyzer.model_id = "qwen/qwen3-embedding-8b"
    analyzer.analyze_batch.side_effect = lambda texts, method: [
        {"score": -0.08} for _ in texts
    ]
    with patch(
        "crypto_sentiment_crawler.processing.semantic_sentiment.SemanticSentimentAnalyzer",
        return_value=analyzer,
    ):
        scorer = UserSentimentScorer(llm_scorer=llm_scorer)
    return scorer, analyzer


def test_llm_scorer_parses_fenced_json_and_clamps_bounds() -> None:
    scorer = OpenRouterLLMSentimentScorer(model="openai/gpt-4o-mini", api_key="sk-test")
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": "```json\n"
                    + json.dumps(
                        {
                            "sentiment_score": 1.8,
                            "is_market_relevant": True,
                            "has_fear_signal": False,
                            "has_euphoria_signal": True,
                            "reason": "Extreme bull case",
                        }
                    )
                    + "\n```"
                }
            }
        ]
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.return_value = mock_resp

    with patch(
        "crypto_sentiment_crawler.processing.llm_sentiment.httpx.Client",
        return_value=mock_client,
    ):
        result = scorer.score_post("BTC bull case", "Cyberattacks make BTC stronger")

    assert result.sentiment_score == 1.0
    assert result.is_market_relevant is True
    assert result.has_fear_signal is False
    assert result.has_euphoria_signal is True
    assert result.model_id == "llm/openai/gpt-4o-mini"


def test_user_scorer_with_llm_skips_non_market_support_posts() -> None:
    llm = MagicMock()
    llm.score_post.return_value = LLMSentimentResult(
        sentiment_score=-0.7,
        is_market_relevant=False,
        has_fear_signal=False,
        has_euphoria_signal=False,
        reason="Wallet migration tech support",
        model_id="llm/openai/gpt-4o-mini",
    )
    scorer, analyzer = _make_scorer(llm)

    res = scorer.score_post(
        _raw_post("Not enough ADA to migrate from SecondFi wallet to new wallet"),
        raw_id=10,
        timestamp="2026-12-21T12:00:00+00:00",
        source="reddit_cardano",
    )
    assert res is None
    analyzer.analyze_batch.assert_not_called()


def test_user_scorer_with_llm_handles_bullish_cyberattack_and_usdc_sarcasm() -> None:
    llm = MagicMock()
    llm.score_post.side_effect = [
        LLMSentimentResult(
            sentiment_score=0.65,
            is_market_relevant=True,
            has_fear_signal=False,
            has_euphoria_signal=False,
            reason="Pro-BTC argument citing bank cyberattack risk",
            model_id="llm/openai/gpt-4o-mini",
        ),
        LLMSentimentResult(
            sentiment_score=-0.45,
            is_market_relevant=True,
            has_fear_signal=True,
            has_euphoria_signal=False,
            reason="Sarcastic praise for USDC during bear market",
            model_id="llm/openai/gpt-4o-mini",
        ),
    ]
    scorer, analyzer = _make_scorer(llm)

    bull = scorer.score_post(
        _raw_post("Deposit insurance doesn't cover cyberattacks: ultimate BTC bull case"),
        raw_id=1,
        timestamp="2026-12-21T12:00:00+00:00",
        source="reddit_btc",
    )
    sarcastic = scorer.score_post(
        _raw_post("Been investing in this coin called USDC and it's going great"),
        raw_id=2,
        timestamp="2026-12-21T12:05:00+00:00",
        source="reddit_cryptoinvesting",
    )

    assert bull is not None
    assert bull.final_score == 0.65
    assert bull.aggregation_method == "llm_structured"
    assert bull.scoring_model == "llm/openai/gpt-4o-mini"
    assert bull.pos_count == 1
    assert bull.neg_count == 0

    assert sarcastic is not None
    assert sarcastic.final_score == -0.45
    assert sarcastic.fear_index == 1.0
    assert sarcastic.neg_count == 1
    analyzer.analyze_batch.assert_not_called()


def test_user_scorer_falls_back_to_embeddings_on_llm_error() -> None:
    llm = MagicMock()
    llm.score_post.side_effect = RuntimeError("OpenRouter timeout")
    scorer, analyzer = _make_scorer(llm)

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


def test_panic_score_detects_llm_calibration_profile() -> None:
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
    # 10 prior days of Qwen3 posts (5/day) provide volume baseline, NOT LLM sentiment baseline.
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

    # Current 24h: 2 LLM-scored posts (-0.45 bearish, +0.10 neutral under -0.25 threshold).
    for idx, (sc, fear) in enumerate([(-0.45, 1.0), (0.10, 0.0)], start=1):
        ts = _iso(idx)
        conn.execute(
            "INSERT INTO sentiment_raw (id, source, timestamp) VALUES (?, 'reddit_bitcoin', ?)",
            (idx, ts),
        )
        conn.execute(
            "INSERT INTO user_sentiment_scores "
            "(raw_id, timestamp, final_score, fear_index, scoring_model, created_at) "
            "VALUES (?, ?, ?, ?, 'llm/openai/gpt-4o-mini', ?)",
            (idx, ts, sc, fear, ts),
        )
    conn.execute(
        "INSERT INTO confounders (timestamp, fear_greed_index, volatility_24h) VALUES (?, 20, 3.5)",
        (_iso(0.5),),
    )

    body = get_reddit_panic_score(conn)
    assert body["bearish_threshold"] == -0.25
    assert body["total_posts"] == 2
    assert body["bearish_posts"] == 1
    assert body["bullish_posts"] == 0
    # Volume baseline still sees the 10 prior days (5 posts/day).
    assert body["baseline_daily_posts"] == 5.0
    assert body["activity_ratio"] == 0.4
    # LLM sentiment baseline has 0 prior LLM days (no contamination from Qwen3 scale).
    assert body["baseline_sentiment"] is None
    conn.close()
