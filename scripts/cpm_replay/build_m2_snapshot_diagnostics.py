#!/usr/bin/env python3
"""Build panel-compatible diagnostics from a recorded M2 inference snapshot."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from crypto_sentiment_crawler.portfolio_diagnostics import build_diagnostics  # noqa: E402


def _current_snapshot(store_path: Path) -> dict:
    if not store_path.is_file():
        raise ValueError("M2 snapshot store does not exist")
    uri = store_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=2)
    try:
        row = conn.execute(
            "SELECT body FROM current_snapshot JOIN snapshots USING(run_id) WHERE singleton=1"
        ).fetchone()
    finally:
        conn.close()
    if not row:
        raise ValueError("M2 snapshot store has no current snapshot")
    return json.loads(row[0])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--snapshot", type=Path)
    source_group.add_argument("--m2-store", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.snapshot:
            snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
            source = str(args.snapshot)
        else:
            snapshot = _current_snapshot(args.m2_store)
            source = str(args.m2_store)
        result = build_diagnostics(snapshot, source)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({"status": "written", "out": str(args.out)}, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
