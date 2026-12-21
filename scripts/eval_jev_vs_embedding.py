#!/usr/bin/env python3
"""Read-only benchmark: current Qwen3 embedding scores vs TypeSafe Jev Decisions API."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
import urllib.request
from pathlib import Path
from typing import Any

from crypto_sentiment_crawler.config import settings
from crypto_sentiment_crawler.processing.jev_sentiment import OpenRouterJevSentimentScorer
from crypto_sentiment_crawler.source_taxonomy import is_market_reddit_source


def _resolve_api_key(env_file: str | None) -> str:
    if os.environ.get("OPENROUTER_API_KEY"):
        return os.environ["OPENROUTER_API_KEY"]
    if settings.openrouter_api_key:
        return settings.openrouter_api_key
    if env_file and Path(env_file).exists():
        for line in Path(env_file).read_text().splitlines():
            if line.strip().startswith("OPENROUTER_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _load_from_api(url: str, limit: int) -> list[dict[str, Any]]:
    endpoint = f"{url.rstrip('/')}/api/dashboard/posts/recent?limit={limit}"
    req = urllib.request.Request(endpoint, headers={"User-Agent": "panicradar-jev-eval/1.0"})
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
            WHERE uss.final_score IS NOT NULL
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


def _label_qwen3(score: float) -> str:
    if score < -0.05:
        return "BEAR"
    if score > 0.05:
        return "BULL"
    return "NEUT"


def _label_jev(score: float) -> str:
    if score <= -0.25:
        return "BEAR"
    if score >= 0.25:
        return "BULL"
    return "NEUT"


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Qwen3 embeddings vs TypeSafe Jev.")
    parser.add_argument("--limit", type=int, default=30, help="Number of recent posts")
    parser.add_argument("--api", default="https://panicradar.ai", help="API base URL")
    parser.add_argument("--db", default=None, help="Optional local SQLite DB path")
    parser.add_argument("--env-file", default=".env", help="Optional .env path for API key")
    parser.add_argument("--model", default="~typesafe/jev-latest", help="Jev model slug")
    parser.add_argument(
        "--market-only",
        action="store_true",
        help="Only evaluate market-discussion subreddits",
    )
    args = parser.parse_args()

    api_key = _resolve_api_key(args.env_file)
    if not api_key:
        raise SystemExit("OPENROUTER_API_KEY not found in env or --env-file")

    raw_posts = (
        _load_from_db(args.db, args.limit)
        if args.db
        else _load_from_api(args.api, args.limit)
    )
    posts = [p for p in raw_posts if isinstance(p.get("score"), (int, float))]
    if args.market_only:
        posts = [p for p in posts if is_market_reddit_source(p.get("source"))]

    scorer = OpenRouterJevSentimentScorer(model=args.model, api_key=api_key)

    print(f"Benchmarking {len(posts)} live posts: Qwen3-Embedding-8B vs {args.model}\n")
    header = (
        f"{'QWEN3':>7} {'QLBL':>4} | {'JEV':>6} {'JLBL':>4} {'REL':>4} "
        f"{'FEAR':>4} {'EUPH':>4} | {'SRC':20} | TITLE"
    )
    print(header)
    print("-" * 125)

    total_cost = 0.0
    latencies: list[float] = []
    resolved_models: set[str] = set()
    rows: list[dict[str, Any]] = []

    for post in posts:
        q_score = float(post["score"])
        t0 = time.perf_counter()
        res = scorer.score_post(
            title=str(post.get("title") or ""),
            content=str(post.get("content") or ""),
            source=str(post.get("source") or ""),
        )
        latencies.append(time.perf_counter() - t0)
        resolved_models.add(res.resolved_model)
        if res.cost_usd is not None:
            total_cost += res.cost_usd

        q_lbl = _label_qwen3(q_score)
        j_lbl = _label_jev(res.sentiment_score) if res.is_market_relevant else "SKIP"
        src = str(post.get("source") or "")
        title = str(post.get("title") or "").replace("\n", " ")[:55]
        print(
            f"{q_score:+7.3f} {q_lbl:>4} | {res.sentiment_score:+6.2f} {j_lbl:>4} "
            f"{res.market_relevance_prob:4.2f} {res.fear_prob:4.2f} {res.euphoria_prob:4.2f} | "
            f"{src[:20]:20} | {title}"
        )
        rows.append(
            {
                "source": src,
                "market_sub": is_market_reddit_source(src),
                "title": str(post.get("title") or ""),
                "q_score": q_score,
                "q_lbl": q_lbl,
                "j_score": res.sentiment_score,
                "j_lbl": j_lbl,
                "rel": res.market_relevance_prob,
                "is_rel": res.is_market_relevant,
                "fear": res.fear_prob,
                "euph": res.euphoria_prob,
            }
        )

    print("\n=== BENCHMARK SUMMARY ===")
    avg_ms = (sum(latencies) / len(latencies) * 1000.0) if latencies else 0.0
    print(f"Resolved model(s): {sorted(resolved_models)}")
    print(
        f"Posts evaluated:   {len(rows)} | Total cost: ${total_cost:.6f} "
        f"| Avg latency: {avg_ms:.0f}ms"
    )

    mkt = [r for r in rows if r["market_sub"]]
    exc_sub = [r for r in rows if not r["market_sub"]]
    jev_skipped_in_mkt = [r for r in mkt if not r["is_rel"]]
    jev_kept_mkt = [r for r in mkt if r["is_rel"]]
    exc_irrel = sum(1 for r in exc_sub if not r["is_rel"])

    print(
        f"Taxonomy split:    {len(mkt)} market-sub, {len(exc_sub)} non-market-sub "
        f"(Jev flagged {exc_irrel}/{len(exc_sub)} non-market-sub irrelevant)"
    )
    print(
        f"In-sub noise caught by Jev: {len(jev_skipped_in_mkt)}/{len(mkt)} market-sub posts "
        f"flagged irrelevant (rel < 0.50)"
    )
    for r in jev_skipped_in_mkt:
        print(
            f"  [SKIP rel={r['rel']:.2f}] qwen={r['q_score']:+.3f} "
            f"[{r['source']}] {r['title'][:75]}"
        )

    q_bear = sum(1 for r in mkt if r["q_lbl"] == "BEAR")
    j_bear = sum(1 for r in jev_kept_mkt if r["j_lbl"] == "BEAR")
    q_bull = sum(1 for r in mkt if r["q_lbl"] == "BULL")
    j_bull = sum(1 for r in jev_kept_mkt if r["j_lbl"] == "BULL")
    n_mkt = max(1, len(mkt))
    n_kept = max(1, len(jev_kept_mkt))
    print(
        f"\nMarket-sub sentiment counts:\n"
        f"  Qwen3 (n={len(mkt):2d}):       BEAR={q_bear:2d} ({q_bear/n_mkt:.0%}) | "
        f"NEUT={len(mkt)-q_bear-q_bull:2d} | BULL={q_bull:2d} ({q_bull/n_mkt:.0%})\n"
        f"  Jev   (n={len(jev_kept_mkt):2d} kept): BEAR={j_bear:2d} ({j_bear/n_kept:.0%}) | "
        f"NEUT={len(jev_kept_mkt)-j_bear-j_bull:2d} | BULL={j_bull:2d} ({j_bull/n_kept:.0%})"
    )

    flips = [
        r
        for r in jev_kept_mkt
        if (r["q_lbl"] == "BEAR" and r["j_lbl"] == "BULL")
        or (r["q_lbl"] == "BULL" and r["j_lbl"] == "BEAR")
    ]
    print(f"\nDirect polarity flips (BEAR <-> BULL) on kept market posts: {len(flips)}")
    for r in flips:
        print(
            f"  qwen={r['q_score']:+.3f}({r['q_lbl']}) -> jev={r['j_score']:+.2f}({r['j_lbl']}) "
            f"[{r['source']}] {r['title'][:75]}"
        )


if __name__ == "__main__":
    main()
