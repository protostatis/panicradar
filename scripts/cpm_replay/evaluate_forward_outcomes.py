#!/usr/bin/env python3
"""Explicit offline forward outcome evaluation; dry-run is strictly read-only."""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from crypto_sentiment_crawler.forward_ledger import ForwardLedger  # noqa: E402
from crypto_sentiment_crawler.forward_outcomes import (  # noqa: E402
    FilePriceProvider,
    evaluate_due_decisions,
)


def _now(value):
    if value is None:
        return datetime.now(timezone.utc)
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("--now must include a timezone")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--price-file", required=True, type=Path)
    parser.add_argument("--now")
    parser.add_argument(
        "--apply", action="store_true", help="append outcomes (default is read-only)"
    )
    parser.add_argument("--json", action="store_true", dest="json_output")
    args = parser.parse_args(argv)
    try:
        now = _now(args.now)
        provider = FilePriceProvider(args.price_file)
        if args.apply:
            if not args.ledger.is_file():
                raise ValueError("ledger file does not exist")
            ledger = ForwardLedger(args.ledger)
            try:
                summary = evaluate_due_decisions(ledger, provider, now)
            finally:
                ledger.close()
        else:
            if not args.ledger.is_file():
                raise ValueError("ledger file does not exist")
            db = sqlite3.connect(f"file:{args.ledger.resolve()}?mode=ro", uri=True)
            try:
                db.row_factory = sqlite3.Row
                ledger = ForwardLedger.__new__(ForwardLedger)
                ledger.db = db
                decisions = ledger.list_decisions()
                ends = [
                    datetime.fromisoformat(d["window_end"].replace("Z", "+00:00"))
                    for d in decisions
                ]
                summary = {
                    "due": sum(
                        d["status"] != "realized" and end <= now
                        for d, end in zip(decisions, ends)
                    ),
                    "open": sum(end > now for end in ends),
                    "already_realized": sum(d["status"] == "realized" for d in decisions),
                    "provider_available": True,
                }
            finally:
                db.close()
        output = (
            json.dumps(summary, sort_keys=True)
            if args.json_output
            else " ".join(f"{k}={v}" for k, v in summary.items() if k != "results")
        )
        print(output)
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
