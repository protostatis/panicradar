#!/usr/bin/env python3
"""Build panel-compatible diagnostics from a recorded M2 inference snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
from pathlib import Path

SCHEMA = "panicradar.recorded-diagnostics.v1"
ASSETS = ("BTC", "ETH", "USD")
MODEL = "ppo_macro_wf_early"


def _unavailable(reason):
    return {"status": "unavailable", "reason": reason}


def _num(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{where} must be a finite number")
    return float(value)


def build_diagnostics(snapshot: dict, source: str = "m2-snapshot") -> dict:
    if not isinstance(snapshot, dict) or snapshot.get("status") != "valid":
        raise ValueError("M2 snapshot must be valid")
    if (
        snapshot.get("model") != MODEL
        or snapshot.get("variant") != "early_yearly_walkforward_macro"
    ):
        raise ValueError("M2 snapshot model/variant is unsupported")
    for field in ("decision_date", "cutoff", "run_id", "model_version", "input_fingerprint"):
        if not isinstance(snapshot.get(field), str) or not snapshot[field].strip():
            raise ValueError(f"M2 snapshot {field} is required")
    weights = snapshot.get("weights")
    if not isinstance(weights, dict) or tuple(weights) != ASSETS:
        raise ValueError("M2 snapshot weights must be ordered BTC, ETH, USD")
    clean_weights = {asset: _num(weights[asset], f"weights.{asset}") for asset in ASSETS}
    if any(value < 0 or value > 1 for value in clean_weights.values()):
        raise ValueError("M2 snapshot weights must be in [0, 1]")
    if abs(sum(clean_weights.values()) - 1.0) > 1e-8:
        raise ValueError("M2 snapshot weights must sum to one")
    costs = snapshot.get("costs")
    if not isinstance(costs, dict):
        raise ValueError("M2 snapshot costs are required")
    cost_bps = _num(costs.get("cost_bps"), "costs.cost_bps")
    cost_rule = costs.get("cost_rule")
    if cost_bps < 0 or not isinstance(cost_rule, str) or not cost_rule.strip():
        raise ValueError("M2 snapshot cost assumptions are invalid")
    for field in ("input_available_at", "input_captured_at", "input_audit_status"):
        if not isinstance(snapshot.get(field), str) or not snapshot[field].strip():
            raise ValueError(f"M2 snapshot {field} is required")
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    return {
        "schema": SCHEMA,
        "identity": {
            "model": MODEL,
            "label": "Macro Allocator",
            "decision_date": snapshot["decision_date"],
            "cutoff": snapshot["cutoff"],
            "framing": "weights at this decision apply to the following week",
        },
        "provenance": {"source": source, "sha256": digest},
        "research_status": "recorded M2 inference snapshot; research paper only, not live advice",
        "decision_status": "recorded M2 snapshot",
        "inputs": {
            "status": "recorded",
            "cutoff": snapshot["cutoff"],
            "input_audit_status": snapshot["input_audit_status"],
            "input_fingerprint": snapshot["input_fingerprint"],
            "input_available_at": snapshot["input_available_at"],
            "input_captured_at": snapshot["input_captured_at"],
        },
        "allocation": {"status": "recorded", "assets": clean_weights},
        "delta_from_prior_frame": _unavailable("prior frame not recorded in single M2 snapshot"),
        "seed_disagreement": _unavailable("seed weights are not recorded in M2 snapshot"),
        "policy_sensitivity": _unavailable("not recorded in M2 snapshot"),
        "feature_attribution": _unavailable("not recorded in M2 snapshot"),
        "costs": {
            "status": "recorded",
            "cost_bps": cost_bps,
            "cost_rule": cost_rule,
        },
    }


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
