#!/usr/bin/env python3
"""Read-only comparison script: existing scores vs OpenRouter LLM structured scorer."""

from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.request
from typing import Any

from crypto_sentiment_crawler.config import settings
from crypto_sentiment_crawler.processing.llm_sentiment import OpenRouterLLMSentimentScorer


def _load_from_api(url: str, limit: int) -> list[dict[str, Any]]:
    endpoint = f"{url.rstrip('/')}/api/dashboard/posts/recent?limit={limit}"
    req = urllib.request.Request(endpoint, headers={"User-Agent": "panicradar-llm-eval/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode())
    return list(data.get("posts", []))


def _load_from_db(db_path: str, limit: int) -> list[dict[str, Any]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT sr.id, sr.source, sr.raw_data, uss.final_score AS score
            FROM sentiment_raw sr
            LEFT JOIN user_sentiment_scores uss ON sr.id = uss.raw_id
            ORDER BY sr.timestamp DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    posts: list[dict[str, Any]] = []
    for row in rows:
        raw = json.loads(row["raw_data"])
        posts.append(
            {
                "id": row["id"],
                "source": row["source"],
                "title": raw.get("title", ""),
                "content": raw.get("text") or raw.get("selftext") or raw.get("body") or "",
                "score": row["score"],
            }
        )
    return posts


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate OpenRouter LLM sentiment scorer.")
    parser.add_argument("--limit", type=int, default=25, help="Number of recent posts to evaluate")
    parser.add_argument("--api", default="https://panicradar.ai", help="API base URL")
    parser.add_argument("--db", default=None, help="Optional local SQLite DB path")
    parser.add_argument(
        "--model",
        default=settings.llm_sentiment_model,
        help="OpenRouter chat model slug",
    )
    args = parser.parse_args()

    posts = _load_from_db(args.db, args.limit) if args.db else _load_from_api(args.api, args.limit)
    scorer = OpenRouterLLMSentimentScorer(model=args.model, api_key=settings.openrouter_api_key)

    print(f"Evaluating {len(posts)} posts with {scorer.model_id} (read-only)\n")
    print(f"{'OLD':>7}  {'LLM':>7}  {'REL':>5}  {'SRC':22}  {'TITLE / REASON'}")
    print("-" * 110)
    for post in posts:
        old_score = post.get("score")
        old_str = f"{float(old_score):+7.3f}" if isinstance(old_score, (int, float)) else "   None"
        res = scorer.score_post(
            title=str(post.get("title") or ""),
            content=str(post.get("content") or ""),
            source=str(post.get("source") or ""),
        )
        rel_str = "YES" if res.is_market_relevant else "NO"
        title = str(post.get("title") or "")[:48]
        print(
            f"{old_str}  {res.sentiment_score:+7.2f}  {rel_str:>5}  "
            f"{str(post.get('source') or '')[:22]:22}  {title} | {res.reason}"
        )


if __name__ == "__main__":
    main()
