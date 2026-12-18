"""Private, fail-closed weekly paper portfolio materialization primitives."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Protocol

ASSETS = ("BTC", "ETH", "USD")
MODEL = "ppo_macro_wf_early"
VARIANT = "early_yearly_walkforward_macro"
ROUND_TOLERANCE = 1e-6
FRESHNESS_DAYS = 9


class InputUnavailable(RuntimeError):
    pass


class ModelUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Inputs:
    available_at: str
    captured_at: str
    fingerprint: str
    audit_status: str
    payload: object


class Provider(Protocol):
    def load_as_of(self, cutoff: datetime) -> Inputs: ...


class Model(Protocol):
    version: str
    def infer(self, inputs: Inputs) -> dict[str, float]: ...


def utc_cutoff(now: datetime) -> datetime:
    """Most recent completed Monday 00:00 UTC (never advance a cutoff)."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)
    monday = now.date() - timedelta(days=now.weekday())
    cutoff = datetime.combine(monday, time.min, timezone.utc)
    return cutoff if now >= cutoff else cutoff - timedelta(days=7)


def validate(snapshot: dict, cutoff: datetime) -> None:
    if snapshot.get("model") != MODEL or snapshot.get("variant") != VARIANT:
        raise ValueError("unexpected model or variant")
    if snapshot.get("decision_date") != cutoff.date().isoformat():
        raise ValueError("decision date does not match UTC cutoff")
    weights = snapshot.get("weights")
    if not isinstance(weights, dict) or tuple(weights) != ASSETS:
        raise ValueError("weights must contain exact ordered universe BTC, ETH, USD")
    values = list(weights.values())
    if any(not isinstance(v, (float, int)) or isinstance(v, bool) or not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("weights must be finite and nonnegative")
    if abs(sum(values) - 1.0) > ROUND_TOLERANCE:
        raise ValueError("weights must sum to one")
    if not snapshot.get("model_version") or not snapshot.get("input_fingerprint"):
        raise ValueError("missing model version or input provenance")
    for key in ("input_available_at", "input_captured_at"):
        stamp = datetime.fromisoformat(snapshot[key].replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.astimezone(timezone.utc) > cutoff:
            raise ValueError(f"{key} missing timezone or after decision cutoff")
    if snapshot.get("costs") is None:
        raise ValueError("cost assumptions are required")


class SnapshotStore:
    """SQLite immutable run history; current() only ever returns valid publications."""
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS snapshots (run_id TEXT PRIMARY KEY, cutoff TEXT NOT NULL, body TEXT NOT NULL, published_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS current_snapshot (singleton INTEGER PRIMARY KEY CHECK(singleton=1), run_id TEXT NOT NULL REFERENCES snapshots(run_id))")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level="IMMEDIATE")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def publish(self, snapshot: dict) -> bool:
        body = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with self._connect() as db:
            existing = db.execute("SELECT body FROM snapshots WHERE run_id=?", (snapshot["run_id"],)).fetchone()
            if existing:
                if existing[0] != body:
                    raise ValueError("run id collision with different snapshot")
                return False
            db.execute("INSERT INTO snapshots VALUES(?,?,?,?)", (snapshot["run_id"], snapshot["decision_date"], body, datetime.now(timezone.utc).isoformat()))
            db.execute("INSERT INTO current_snapshot VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET run_id=excluded.run_id", (snapshot["run_id"],))
        return True

    def current(self, now: datetime | None = None) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT body FROM current_snapshot JOIN snapshots USING(run_id) WHERE singleton=1").fetchone()
        if not row:
            return None
        value = json.loads(row[0])
        asof = date.fromisoformat(value["decision_date"])
        today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
        value["visibility_status"] = "stale" if (today - asof).days > FRESHNESS_DAYS else "available"
        return value


def materialize(provider: Provider, model: Model, store: SnapshotStore, now: datetime) -> dict:
    if os.environ.get("PANICRADAR_PRIVATE_RUN") != "1":
        raise PermissionError("private scheduled run disabled; set PANICRADAR_PRIVATE_RUN=1 explicitly")
    cutoff = utc_cutoff(now)
    inputs = provider.load_as_of(cutoff)
    available = datetime.fromisoformat(inputs.available_at.replace("Z", "+00:00"))
    captured = datetime.fromisoformat(inputs.captured_at.replace("Z", "+00:00"))
    if available.tzinfo is None or captured.tzinfo is None or available > cutoff or captured > cutoff:
        raise InputUnavailable("actual input availability/capture is later than cutoff")
    weights = model.infer(inputs)
    identity = {"cutoff": cutoff.isoformat(), "model": MODEL, "variant": VARIANT,
                "version": model.version, "inputs": inputs.fingerprint}
    run_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    snapshot = {"run_id": run_id, "decision_date": cutoff.date().isoformat(), "assets": list(ASSETS),
                "weights": weights, "model": MODEL, "variant": VARIANT,
                "model_version": model.version, "input_fingerprint": inputs.fingerprint,
                "input_available_at": inputs.available_at, "input_captured_at": inputs.captured_at,
                "input_audit_status": inputs.audit_status, "costs": {"status": "declared_by_model_adapter"},
                "status": "valid"}
    validate(snapshot, cutoff)
    store.publish(snapshot)
    return snapshot


class ProductionAdapter:
    """No checked-in trained checkpoint/data exists; intentionally never fabricates output."""
    version = "unavailable"
    def infer(self, inputs: Inputs) -> dict[str, float]:
        raise ModelUnavailable("PPO macro inference requires an externally provisioned, audited checkpoint and PIT inputs")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-private-run", action="store_true")
    parser.add_argument("--store", default="var/private_weekly_portfolio.sqlite3")
    args = parser.parse_args()
    if args.enable_private_run:
        os.environ["PANICRADAR_PRIVATE_RUN"] = "1"
    # No provider/checkpoint adapter is enabled by default; absence is an explicit failed run.
    raise SystemExit("No production provider/checkpoint configured. See scripts/cpm_replay/WEEKLY_INFERENCE.md")


if __name__ == "__main__":
    main()
