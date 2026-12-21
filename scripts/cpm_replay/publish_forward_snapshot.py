"""Dry-run (default) or explicitly apply current M2 snapshot to M4 ledger."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from scripts.cpm_replay.weekly_inference import CUTOFF_TIME, CUTOFF_WEEKDAY
except ImportError:
    from weekly_inference import CUTOFF_TIME, CUTOFF_WEEKDAY

try:
    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from crypto_sentiment_crawler.portfolio_publication import publish_validated_snapshot
except ImportError:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from crypto_sentiment_crawler.portfolio_publication import publish_validated_snapshot

MIN_WINDOW_LEAD_HOURS = 24
CRON_PUBLISH_ENV = "PANICRADAR_CRON_PUBLISH"


def _parse_utc_arg(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} must be a timezone-aware ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must include a timezone")
    return parsed.astimezone(timezone.utc)


def resolve_publication_window(
    published_at: str | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    *,
    cutoff: str | None = None,
    now: datetime | None = None,
) -> tuple[str, str, str]:
    """Resolve and validate publication timing.

    Automatic windows are deterministic from the M2 Friday 00:10 UTC cutoff:
    [cutoff+7d, cutoff+14d). Publication must finish at least 24h before the
    window starts; a later recovery is refused rather than joining a window
    allocated to a newer cutoff. Explicit timestamps remain available for
    manual CLI use and still require published_at < window_start < window_end.
    """
    if published_at:
        published = _parse_utc_arg(published_at, "published_at")
    else:
        published = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(
            microsecond=0
        )
    automatic = not window_start
    if window_start:
        start = _parse_utc_arg(window_start, "window_start")
        default_end = start + timedelta(days=7)
    else:
        if not cutoff:
            raise ValueError("input_cutoff is required for automatic publication window")
        cutoff_dt = _parse_utc_arg(cutoff, "input_cutoff")
        if cutoff_dt.weekday() != CUTOFF_WEEKDAY or cutoff_dt.time() != CUTOFF_TIME:
            raise ValueError("automatic publication requires a Friday 00:10 UTC cutoff")
        start = cutoff_dt + timedelta(days=7)
        default_end = start + timedelta(days=7)
    end = _parse_utc_arg(window_end, "window_end") if window_end else default_end
    if start <= published:
        raise ValueError("window_start must be strictly after published_at")
    if automatic and start - published < timedelta(hours=MIN_WINDOW_LEAD_HOURS):
        raise ValueError(
            "publication deadline passed: return window starts less than 24 hours "
            "after publication"
        )
    if end <= start:
        raise ValueError("window_end must be after window_start")
    return published.isoformat(), start.isoformat(), end.isoformat()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--benchmark", required=True)
    p.add_argument("--previous-weights")
    p.add_argument("--published-at")
    p.add_argument("--window-start")
    p.add_argument("--window-end")
    p.add_argument("--decision-id")
    p.add_argument("--cost-rule")
    p.add_argument("--input-cutoff")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    cron_publish = os.environ.get(CRON_PUBLISH_ENV) == "1"
    try:
        if cron_publish and any((a.published_at, a.window_start, a.window_end)):
            raise ValueError("cron publication does not allow timing overrides")
        store_path = Path(a.store).resolve()
        if not store_path.is_file():
            raise ValueError("M2 snapshot store is unavailable")
        reader = sqlite3.connect(store_path.as_uri() + "?mode=ro", uri=True)
        try:
            row = reader.execute(
                "SELECT body FROM current_snapshot JOIN snapshots USING(run_id) WHERE singleton=1"
            ).fetchone()
        finally:
            reader.close()
        snapshot = json.loads(row[0]) if row else None
        if not snapshot or snapshot.get("status") != "valid":
            raise ValueError("no valid current M2 snapshot")

        def obj(s):
            x = json.loads(s)
            if not isinstance(x, dict):
                raise ValueError("context must be JSON objects")
            return x

        def timing():
            return resolve_publication_window(
                a.published_at,
                a.window_start,
                a.window_end,
                cutoff=a.input_cutoff or snapshot.get("cutoff"),
            )

        if not a.apply:
            published_at, window_start, window_end = timing()
            print(
                json.dumps(
                    {
                        "status": "dry-run",
                        "run_id": snapshot["run_id"],
                        "decision_date": snapshot["decision_date"],
                        "published_at": published_at,
                        "window_start": window_start,
                        "window_end": window_end,
                    },
                    sort_keys=True,
                )
            )
            return 0
        ledger = ForwardLedger(a.ledger)
        try:
            decisions = ledger.list_decisions()
            existing = next(
                (item for item in decisions if item["run_id"] == snapshot["run_id"]),
                None,
            )
            if existing is not None:
                weights = snapshot.get("weights", {})
                same_weights = all(
                    abs(
                        float(existing["weights"].get(asset, 0.0))
                        - float(weights.get(asset, -1.0))
                    )
                    <= 1e-8
                    for asset in ("BTC", "ETH", "USD")
                )
                if (
                    existing["model_version"] != snapshot.get("model_version")
                    or not same_weights
                ):
                    raise ValueError("existing publication for run_id conflicts with snapshot")
                print(
                    json.dumps(
                        {"status": "already-published", "run_id": snapshot["run_id"]},
                        sort_keys=True,
                    )
                )
                return 0
            if a.previous_weights is None:
                if not decisions:
                    raise ValueError("--previous-weights required for first forward publication")
                previous_weights = decisions[-1]["weights"]
            else:
                previous_weights = obj(a.previous_weights)
            published_at, window_start, window_end = timing()
            if cron_publish:
                start_dt = _parse_utc_arg(window_start, "window_start")
                current = datetime.now(timezone.utc)
                min_lead = timedelta(hours=MIN_WINDOW_LEAD_HOURS) - timedelta(seconds=2)
                if start_dt - current < min_lead:
                    raise ValueError("publication deadline passed at write boundary")
            created = publish_validated_snapshot(
                ledger,
                snapshot,
                published_at=published_at,
                window_start=window_start,
                window_end=window_end,
                benchmark=obj(a.benchmark),
                previous_weights=previous_weights,
                decision_id=a.decision_id,
                input_cutoff=a.input_cutoff,
                cost_rule=a.cost_rule,
            )
        finally:
            ledger.close()
        print(
            json.dumps(
                {
                    "status": "published" if created else "already-published",
                    "run_id": snapshot["run_id"],
                },
                sort_keys=True,
            )
        )
        return 0
    except Exception as e:
        print(json.dumps({"status": "failed", "error": str(e)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
