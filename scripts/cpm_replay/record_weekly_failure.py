#!/usr/bin/env python3
"""Record a failed scheduled weekly attempt without replacing a valid snapshot."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.cpm_replay.weekly_inference import (  # noqa: E402
    PRIVATE_RUN_ENV,
    SnapshotStore,
    _parse_utc,
    utc_cutoff,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True)
    parser.add_argument("--message", default="weekly activation preflight failed")
    parser.add_argument("--now")
    args = parser.parse_args()
    if os.environ.get(PRIVATE_RUN_ENV) != "1":
        parser.error(f"recording a weekly failure requires {PRIVATE_RUN_ENV}=1")
    try:
        now = _parse_utc(args.now, "now") if args.now else datetime.now(timezone.utc)
        cutoff = utc_cutoff(now)
        SnapshotStore(args.store).record_event(
            cutoff, "failed", args.message[:2000], now
        )
        print(
            json.dumps(
                {"status": "recorded_failure", "cutoff": cutoff.isoformat()},
                sort_keys=True,
            )
        )
        return 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
