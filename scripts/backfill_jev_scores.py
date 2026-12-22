#!/usr/bin/env python3
"""Concurrent, resumable TypeSafe Jev backfill CLI (shadow eval & cutover modes).

Shadow mode (default, safe — never mutates user_sentiment_scores):
    uv run python scripts/backfill_jev_scores.py \
        --db data/sentiment_prod_copy.db \
        --mode shadow \
        --start 2026-07-26 \
        --workers 8

Cutover mode (automatic pre-backfill SQLite backup, updates last N days in-place):
    uv run python scripts/backfill_jev_scores.py \
        --db /opt/crypto-sentiment/data/sentiment.db \
        --mode cutover \
        --days 60 \
        --workers 8
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crypto_sentiment_crawler.config import settings
from crypto_sentiment_crawler.maintenance.deployment_checks import create_verified_backup
from crypto_sentiment_crawler.processing.jev_sentiment import (
    JevSentimentResult,
    OpenRouterJevSentimentScorer,
)
from crypto_sentiment_crawler.source_taxonomy import is_market_reddit_source

logger = logging.getLogger("backfill_jev")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

SHADOW_SCHEMA_TEMPLATE = """
CREATE TABLE IF NOT EXISTS {table} (
    raw_id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    source TEXT NOT NULL,
    qwen3_score REAL,
    sentiment_score REAL NOT NULL,
    market_relevance_prob REAL NOT NULL,
    is_market_relevant INTEGER NOT NULL,
    fear_prob REAL NOT NULL,
    euphoria_prob REAL NOT NULL,
    has_fear_signal INTEGER NOT NULL,
    has_euphoria_signal INTEGER NOT NULL,
    confidence REAL NOT NULL,
    resolved_model TEXT NOT NULL,
    cost_usd REAL,
    scored_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_{table}_timestamp ON {table}(timestamp);
CREATE INDEX IF NOT EXISTS idx_{table}_source ON {table}(source);
"""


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


def _extract_title_content(raw_data_str: str) -> tuple[str, str]:
    try:
        data = json.loads(raw_data_str)
    except (json.JSONDecodeError, TypeError):
        return "", ""

    title = str(data.get("title") or "").strip()
    parts: list[str] = []
    body = data.get("content") or data.get("text") or data.get("selftext") or data.get("body")
    if isinstance(body, str) and body.strip():
        parts.append(body.strip())

    meta = data.get("metadata")
    if isinstance(meta, dict):
        comments = meta.get("comments") or []
        if isinstance(comments, list):
            for c in comments[:12]:
                if isinstance(c, dict):
                    cbody = str(c.get("body") or "").strip()
                    if cbody and len(cbody) >= 15:
                        parts.append(cbody)
    return title, "\n\n".join(parts)


def _validate_table_name(table: str) -> str:
    if not table.replace("_", "").isalnum():
        raise ValueError(f"Unsafe table name: {table!r}")
    return table


def _ensure_shadow_table(conn: sqlite3.Connection, table: str) -> None:
    safe_table = _validate_table_name(table)
    conn.executescript(SHADOW_SCHEMA_TEMPLATE.format(table=safe_table))
    conn.commit()


def _load_candidate_rows(
    conn: sqlite3.Connection,
    *,
    start_str: str,
    end_str: str | None,
    mode: str,
    shadow_table: str,
    market_only: bool,
    limit: int | None,
) -> list[dict[str, Any]]:
    params: list[Any] = [start_str]
    end_clause = ""
    if end_str:
        end_clause = "AND uss.timestamp < ?"
        params.append(end_str)

    if mode == "shadow":
        safe_table = _validate_table_name(shadow_table)
        skip_clause = f"AND uss.raw_id NOT IN (SELECT raw_id FROM {safe_table})"
    else:
        skip_clause = (
            "AND LOWER(COALESCE(uss.scoring_model, '')) NOT LIKE 'typesafe/jev%' "
            "AND LOWER(COALESCE(uss.scoring_model, '')) NOT LIKE '%jev%'"
        )

    limit_clause = f"LIMIT {int(limit)}" if limit else ""
    rows = conn.execute(
        f"""
        SELECT
            uss.id AS score_row_id,
            uss.raw_id,
            uss.timestamp,
            sr.source,
            sr.raw_data,
            uss.final_score AS qwen3_score,
            uss.fear_index,
            uss.euphoria_index
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        WHERE uss.timestamp >= ?
          {end_clause}
          AND uss.final_score IS NOT NULL
          AND LOWER(sr.source) LIKE 'reddit_%'
          {skip_clause}
        ORDER BY uss.timestamp ASC
        {limit_clause}
        """,
        params,
    ).fetchall()

    candidates: list[dict[str, Any]] = []
    for row in rows:
        source = str(row["source"] or "")
        if market_only and not is_market_reddit_source(source):
            continue
        title, content = _extract_title_content(row["raw_data"])
        if not title and not content:
            continue
        candidates.append(
            {
                "score_row_id": int(row["score_row_id"]),
                "raw_id": int(row["raw_id"]),
                "timestamp": str(row["timestamp"]),
                "source": source,
                "title": title,
                "content": content,
                "qwen3_score": float(row["qwen3_score"]),
                "fear_index": float(row["fear_index"] or 0.0),
                "euphoria_index": float(row["euphoria_index"] or 0.0),
            }
        )
    return candidates


def run_backfill(
    *,
    db_path: str,
    scorer: OpenRouterJevSentimentScorer,
    mode: str = "shadow",
    shadow_table: str = "jev_shadow_scores",
    start_str: str = "2026-07-26",
    end_str: str | None = None,
    market_only: bool = True,
    workers: int = 8,
    commit_every: int = 50,
    limit: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run shadow or cutover Jev backfill against ``db_path``."""
    if mode not in ("shadow", "cutover"):
        raise ValueError(f"Unsupported mode: {mode!r}")

    db_file = Path(db_path)
    if mode == "cutover" and not dry_run:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = db_file.with_name(f"{db_file.stem}_pre_jev_cutover_{stamp}.db")
        logger.info("Creating verified pre-cutover backup at %s", backup_path)
        create_verified_backup(db_file, backup_path)

    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    if mode == "shadow" and not dry_run:
        _ensure_shadow_table(conn, shadow_table)
    elif mode == "shadow":
        # Check whether shadow table exists so resume filtering works in dry-run too.
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (shadow_table,),
        ).fetchone()
        if not exists:
            shadow_table_for_query = None
        else:
            shadow_table_for_query = shadow_table
    else:
        shadow_table_for_query = shadow_table

    if mode == "shadow" and dry_run and shadow_table_for_query is None:
        # Query without NOT IN clause when table doesn't exist yet in dry-run.
        conn_tmp_skip = ""
        params: list[Any] = [start_str]
        end_clause = ""
        if end_str:
            end_clause = "AND uss.timestamp < ?"
            params.append(end_str)
        limit_clause = f"LIMIT {int(limit)}" if limit else ""
        raw_rows = conn.execute(
            f"""
            SELECT uss.id AS score_row_id, uss.raw_id, uss.timestamp, sr.source,
                   sr.raw_data, uss.final_score AS qwen3_score,
                   uss.fear_index, uss.euphoria_index
            FROM user_sentiment_scores uss
            JOIN sentiment_raw sr ON uss.raw_id = sr.id
            WHERE uss.timestamp >= ? {end_clause}
              AND uss.final_score IS NOT NULL
              AND LOWER(sr.source) LIKE 'reddit_%'
              {conn_tmp_skip}
            ORDER BY uss.timestamp ASC
            {limit_clause}
            """,
            params,
        ).fetchall()
        candidates = []
        for row in raw_rows:
            src = str(row["source"] or "")
            if market_only and not is_market_reddit_source(src):
                continue
            title, content = _extract_title_content(row["raw_data"])
            if not title and not content:
                continue
            candidates.append(
                {
                    "score_row_id": int(row["score_row_id"]),
                    "raw_id": int(row["raw_id"]),
                    "timestamp": str(row["timestamp"]),
                    "source": src,
                    "title": title,
                    "content": content,
                    "qwen3_score": float(row["qwen3_score"]),
                    "fear_index": float(row["fear_index"] or 0.0),
                    "euphoria_index": float(row["euphoria_index"] or 0.0),
                }
            )
    else:
        candidates = _load_candidate_rows(
            conn,
            start_str=start_str,
            end_str=end_str,
            mode=mode,
            shadow_table=shadow_table,
            market_only=market_only,
            limit=limit,
        )

    logger.info(
        "Found %d candidate posts (mode=%s, start=%s, market_only=%s, dry_run=%s)",
        len(candidates),
        mode,
        start_str,
        market_only,
        dry_run,
    )
    if not candidates or dry_run:
        conn.close()
        return {
            "candidates": len(candidates),
            "scored": 0,
            "skipped_irrelevant": 0,
            "errors": 0,
            "cost_usd": 0.0,
            "dry_run": dry_run,
        }

    def _score_item(
        item: dict[str, Any],
    ) -> tuple[dict[str, Any], JevSentimentResult | None, str | None]:
        try:
            res = scorer.score_post(
                title=item["title"],
                content=item["content"],
                source=item["source"],
            )
            return item, res, None
        except Exception as exc:
            return item, None, str(exc)

    t0 = time.perf_counter()
    scored = 0
    skipped_irrelevant = 0
    errors = 0
    total_cost = 0.0
    pending_writes = 0
    safe_table = _validate_table_name(shadow_table)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [executor.submit(_score_item, item) for item in candidates]
        for idx, fut in enumerate(as_completed(futures), start=1):
            item, res, err = fut.result()
            if err or res is None:
                errors += 1
                logger.warning("Failed raw_id=%s: %s", item["raw_id"], err)
                continue

            if res.cost_usd is not None:
                total_cost += res.cost_usd

            if mode == "shadow":
                conn.execute(
                    f"""
                    INSERT OR REPLACE INTO {safe_table} (
                        raw_id, timestamp, source, qwen3_score,
                        sentiment_score, market_relevance_prob, is_market_relevant,
                        fear_prob, euphoria_prob, has_fear_signal, has_euphoria_signal,
                        confidence, resolved_model, cost_usd, scored_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["raw_id"],
                        item["timestamp"],
                        item["source"],
                        item["qwen3_score"],
                        res.sentiment_score,
                        res.market_relevance_prob,
                        1 if res.is_market_relevant else 0,
                        res.fear_prob,
                        res.euphoria_prob,
                        1 if res.has_fear_signal else 0,
                        1 if res.has_euphoria_signal else 0,
                        res.confidence,
                        res.resolved_model,
                        res.cost_usd,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                scored += 1
                if not res.is_market_relevant:
                    skipped_irrelevant += 1
            else:
                if not res.is_market_relevant:
                    conn.execute(
                        "DELETE FROM user_sentiment_scores WHERE id = ?",
                        (item["score_row_id"],),
                    )
                    skipped_irrelevant += 1
                else:
                    fear_idx = max(
                        item["fear_index"],
                        res.fear_prob if res.has_fear_signal else 0.0,
                    )
                    euph_idx = max(
                        item["euphoria_index"],
                        res.euphoria_prob if res.has_euphoria_signal else 0.0,
                    )
                    pos_c = 1 if res.sentiment_score > 0.25 else 0
                    neg_c = 1 if res.sentiment_score < -0.25 else 0
                    neu_c = 1 if -0.25 <= res.sentiment_score <= 0.25 else 0
                    conn.execute(
                        """
                        UPDATE user_sentiment_scores
                        SET title_score = ?,
                            body_score = ?,
                            final_score = ?,
                            aggregation_method = 'jev_decision',
                            scoring_model = ?,
                            fear_index = ?,
                            euphoria_index = ?,
                            pos_count = ?,
                            neg_count = ?,
                            neu_count = ?
                        WHERE id = ?
                        """,
                        (
                            res.sentiment_score,
                            res.sentiment_score,
                            res.sentiment_score,
                            res.resolved_model,
                            fear_idx,
                            euph_idx,
                            pos_c,
                            neg_c,
                            neu_c,
                            item["score_row_id"],
                        ),
                    )
                    scored += 1

            pending_writes += 1
            if pending_writes >= commit_every:
                conn.commit()
                pending_writes = 0
                elapsed = time.perf_counter() - t0
                logger.info(
                    "Progress %d/%d | scored=%d irrelevant=%d errors=%d cost=$%.5f (%.1fs)",
                    idx,
                    len(candidates),
                    scored,
                    skipped_irrelevant,
                    errors,
                    total_cost,
                    elapsed,
                )

    conn.commit()
    conn.close()
    elapsed = time.perf_counter() - t0
    summary = {
        "candidates": len(candidates),
        "scored": scored,
        "skipped_irrelevant": skipped_irrelevant,
        "errors": errors,
        "cost_usd": round(total_cost, 6),
        "elapsed_seconds": round(elapsed, 2),
        "mode": mode,
    }
    logger.info("Backfill complete: %s", json.dumps(summary))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Reddit posts using TypeSafe Jev.")
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument(
        "--mode",
        choices=("shadow", "cutover"),
        default="shadow",
        help="shadow writes to sidecar table; cutover updates user_sentiment_scores after backup",
    )
    parser.add_argument(
        "--table",
        default="jev_shadow_scores",
        help="Sidecar table name for shadow mode",
    )
    parser.add_argument("--days", type=int, default=None, help="Lookback N days from now (UTC)")
    parser.add_argument("--start", default=None, help="Start date (YYYY-MM-DD), inclusive")
    parser.add_argument("--end", default=None, help="End date (YYYY-MM-DD), exclusive")
    parser.add_argument("--include-non-market", action="store_true", help="Include non-market subs")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent OpenRouter workers")
    parser.add_argument("--limit", type=int, default=None, help="Max posts to process")
    parser.add_argument("--model", default="~typesafe/jev-latest", help="Jev model slug")
    parser.add_argument("--relevance-threshold", type=float, default=0.5)
    parser.add_argument("--env-file", default=".env", help="Optional .env file for API key")
    parser.add_argument("--dry-run", action="store_true", help="Count candidates without scoring")
    args = parser.parse_args()

    if args.days is not None:
        start_str = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime("%Y-%m-%d")
    elif args.start:
        start_str = args.start
    else:
        start_str = "2026-07-26"

    api_key = _resolve_api_key(args.env_file)
    if not api_key and not args.dry_run:
        raise SystemExit("OPENROUTER_API_KEY not found in env or --env-file")

    scorer = (
        OpenRouterJevSentimentScorer(
            model=args.model,
            api_key=api_key,
            relevance_threshold=args.relevance_threshold,
        )
        if not args.dry_run
        else None
    )
    run_backfill(
        db_path=args.db,
        scorer=scorer,  # type: ignore[arg-type]
        mode=args.mode,
        shadow_table=args.table,
        start_str=start_str,
        end_str=args.end,
        market_only=not args.include_non_market,
        workers=args.workers,
        limit=args.limit,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
