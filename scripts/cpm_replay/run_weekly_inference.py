"""Run one explicitly opted-in private weekly inference; never schedules jobs."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone

try:
    from .m2_adapters import FileInputProvider
    from .macro_policy_adapter import MacroPolicyAdapter
    from .weekly_inference import (
        PRIVATE_RUN_ENV,
        RunPolicy,
        SnapshotStore,
        _parse_utc,
        run_once,
        utc_cutoff,
    )
except ImportError:
    from m2_adapters import FileInputProvider
    from macro_policy_adapter import MacroPolicyAdapter
    from weekly_inference import (
        PRIVATE_RUN_ENV,
        RunPolicy,
        SnapshotStore,
        _parse_utc,
        run_once,
        utc_cutoff,
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-file", required=True)
    p.add_argument("--checkpoint-manifest", required=True)
    p.add_argument("--store", required=True)
    p.add_argument("--now")
    p.add_argument("--allow-non-pit-audit", action="store_true")
    a = p.parse_args()
    if os.environ.get(PRIVATE_RUN_ENV) != "1":
        p.error(f"private run requires {PRIVATE_RUN_ENV}=1")
    try:
        now = _parse_utc(a.now, "now") if a.now else datetime.now(timezone.utc)
        store = SnapshotStore(a.store)
        try:
            adapter = MacroPolicyAdapter(a.checkpoint_manifest)
        except Exception as exc:
            cutoff = utc_cutoff(now)
            try:
                store.record_event(cutoff, "failed", f"checkpoint adapter init failed: {exc}", now)
            except Exception:
                pass
            print(
                json.dumps(
                    {"status": "failed", "cutoff": cutoff.isoformat(), "error": str(exc)},
                    sort_keys=True,
                )
            )
            return 1
        result = run_once(
            FileInputProvider(a.input_file),
            adapter,
            store,
            now,
            policy=RunPolicy(max_input_age_days=14, require_pit_audit=not a.allow_non_pit_audit),
        )
        safe = {k: result[k] for k in ("status", "cutoff")}
        if result["status"] == "published":
            safe["run_id"] = result["snapshot"]["run_id"]
        else:
            safe["error"] = result.get("error")
        print(json.dumps(safe, sort_keys=True))
        return 0 if result["status"] == "published" else 1
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
