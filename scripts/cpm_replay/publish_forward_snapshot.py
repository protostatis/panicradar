"""Dry-run (default) or explicitly apply current M2 snapshot to M4 ledger."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

try:
    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from crypto_sentiment_crawler.portfolio_publication import publish_validated_snapshot

except ImportError:
    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from crypto_sentiment_crawler.portfolio_publication import publish_validated_snapshot


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--benchmark", required=True)
    p.add_argument("--previous-weights")
    p.add_argument("--published-at", required=True)
    p.add_argument("--window-start", required=True)
    p.add_argument("--window-end", required=True)
    p.add_argument("--decision-id")
    p.add_argument("--cost-rule")
    p.add_argument("--input-cutoff")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    try:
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

        if not a.apply:
            print(
                json.dumps(
                    {
                        "status": "dry-run",
                        "run_id": snapshot["run_id"],
                        "decision_date": snapshot["decision_date"],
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
            created = publish_validated_snapshot(
                ledger,
                snapshot,
                published_at=a.published_at,
                window_start=a.window_start,
                window_end=a.window_end,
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
