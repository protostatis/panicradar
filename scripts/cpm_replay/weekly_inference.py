#!/usr/bin/env python3
"""Private weekly portfolio inference materialization and validation boundary.

This module implements the M2 orchestration contract. It does not include a
provisioned point-in-time data provider or trained checkpoint: production
inference must fail closed until those are supplied and reviewed outside Git.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, Protocol

ASSETS = ("BTC", "ETH", "USD")
MODEL = "ppo_macro_wf_early"
VARIANT = "early_yearly_walkforward_macro"
ROUND_TOLERANCE = 1e-8
FRESHNESS_DAYS = 9
CUTOFF_WEEKDAY = 4  # Friday, the session after the Thursday weekly frame closes
CUTOFF_TIME = time(0, 10)  # UTC ingest grace after the Friday 00:00 close
PRIVATE_RUN_ENV = "PANICRADAR_PRIVATE_RUN"
LOGGER = logging.getLogger(__name__)


class InputUnavailableError(RuntimeError):
    """The requested cutoff could not be satisfied with timely inputs."""


class ModelUnavailableError(RuntimeError):
    """No approved model/checkpoint is available for inference."""


@dataclass(frozen=True)
class RunPolicy:
    max_input_age_days: int = 14
    require_pit_audit: bool = False
    approved_versions: frozenset[str] | set[str] | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.max_input_age_days, bool)
            or not isinstance(self.max_input_age_days, int)
            or self.max_input_age_days < 0
        ):
            raise ValueError("max_input_age_days must be a nonnegative integer")
        if not isinstance(self.require_pit_audit, bool):
            raise ValueError("require_pit_audit must be a boolean")
        if self.approved_versions is not None and (
            not self.approved_versions
            or any(not isinstance(v, str) or not v.strip() for v in self.approved_versions)
        ):
            raise ValueError("approved_versions must be a nonempty set of version strings")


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
    costs: dict

    def infer(self, inputs: Inputs) -> dict[str, float]: ...


def utc_cutoff(now: datetime) -> datetime:
    """Return the most recent completed Friday 00:10 UTC cutoff."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)
    days_since = (now.weekday() - CUTOFF_WEEKDAY) % 7
    cutoff = datetime.combine(
        now.date() - timedelta(days=days_since), CUTOFF_TIME, timezone.utc
    )
    return cutoff if now >= cutoff else cutoff - timedelta(days=7)


def _parse_utc(value: object, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} must be a valid ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate(snapshot: dict, cutoff: datetime) -> None:
    """Validate a complete run before it can become the current snapshot."""
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot must be an object")
    if cutoff.tzinfo is None:
        raise ValueError("cutoff must be timezone-aware")
    cutoff_utc = cutoff.astimezone(timezone.utc)
    if snapshot.get("model") != MODEL or snapshot.get("variant") != VARIANT:
        raise ValueError("unexpected model or variant")
    if snapshot.get("decision_date") != cutoff_utc.date().isoformat():
        raise ValueError("decision date does not match UTC cutoff")
    if _parse_utc(snapshot.get("cutoff"), "cutoff") != cutoff_utc:
        raise ValueError("snapshot cutoff does not match UTC cutoff")
    if snapshot.get("assets") != list(ASSETS):
        raise ValueError("assets must be the exact ordered universe BTC, ETH, USD")
    weights = snapshot.get("weights")
    if not isinstance(weights, dict) or tuple(weights) != ASSETS:
        raise ValueError("weights must contain exact ordered universe BTC, ETH, USD")
    values = list(weights.values())
    if any(
        isinstance(value, bool)
        or not isinstance(value, (float, int))
        or not math.isfinite(value)
        or value < 0
        for value in values
    ):
        raise ValueError("weights must be finite and nonnegative")
    if abs(sum(values) - 1.0) > ROUND_TOLERANCE:
        raise ValueError("weights must sum to one")
    if not isinstance(snapshot.get("model_version"), str) or not snapshot["model_version"].strip():
        raise ValueError("missing model version")
    if (
        not isinstance(snapshot.get("input_fingerprint"), str)
        or not snapshot["input_fingerprint"].strip()
    ):
        raise ValueError("missing input fingerprint")
    for key in ("input_available_at", "input_captured_at"):
        stamp = _parse_utc(snapshot.get(key), key)
        if stamp > cutoff_utc:
            raise ValueError(f"{key} is after the decision cutoff")
    _validate_costs(snapshot.get("costs"), "snapshot.costs")


def _validate_costs(costs: object, label: str) -> None:
    if not isinstance(costs, dict):
        raise ValueError(f"{label} assumptions are required")
    bps = costs.get("cost_bps")
    if (
        isinstance(bps, bool)
        or not isinstance(bps, (int, float))
        or not math.isfinite(bps)
        or bps < 0
    ):
        raise ValueError(f"{label}.cost_bps must be finite and nonnegative")
    rule = costs.get("cost_rule")
    if not isinstance(rule, str) or not rule.strip():
        raise ValueError(f"{label}.cost_rule is required")


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class SnapshotStore:
    """Atomic SQLite run history; only validated publications switch current."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        try:
            conn.executescript(
                """
                PRAGMA journal_mode=DELETE;
                CREATE TABLE IF NOT EXISTS snapshots (
                  run_id TEXT PRIMARY KEY,
                  cutoff TEXT NOT NULL,
                  body TEXT NOT NULL,
                  published_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS current_snapshot (
                  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                  run_id TEXT NOT NULL REFERENCES snapshots(run_id)
                );
                CREATE TABLE IF NOT EXISTS run_events (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  cutoff TEXT NOT NULL,
                  status TEXT NOT NULL,
                  recorded_at TEXT NOT NULL,
                  message TEXT NOT NULL
                );
                """
            )
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    def publish(self, snapshot: dict) -> bool:
        """Publish atomically; identical retries are no-ops, conflicts fail."""
        body = _canonical(snapshot)
        run_id = snapshot["run_id"]
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT body FROM snapshots WHERE run_id=?", (run_id,)
            ).fetchone()
            if existing:
                if existing[0] != body:
                    try:
                        stored = json.loads(existing[0])
                    except json.JSONDecodeError:
                        stored = None
                    legacy = dict(snapshot)
                    legacy.pop("cutoff", None)
                    if not (
                        isinstance(stored, dict)
                        and "cutoff" not in stored
                        and stored == legacy
                    ):
                        raise ValueError("run id collision with different snapshot")
                conn.rollback()
                return False
            same_cutoff = conn.execute(
                "SELECT body FROM snapshots WHERE cutoff=?", (snapshot["decision_date"],)
            ).fetchone()
            if same_cutoff:
                raise ValueError("same cutoff already has a different snapshot")
            current = conn.execute(
                "SELECT s.cutoff FROM current_snapshot c "
                "JOIN snapshots s USING(run_id) WHERE c.singleton=1"
            ).fetchone()
            conn.execute(
                "INSERT INTO snapshots VALUES(?,?,?,?)",
                (run_id, snapshot["decision_date"], body, datetime.now(timezone.utc).isoformat()),
            )
            # Keep historical runs but never regress the visible snapshot when
            # a delayed run for an older cutoff arrives after a newer one.
            if current is None or snapshot["decision_date"] >= current[0]:
                conn.execute(
                    "INSERT INTO current_snapshot VALUES(1,?) "
                    "ON CONFLICT(singleton) DO UPDATE SET run_id=excluded.run_id",
                    (run_id,),
                )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def record_event(
        self, cutoff: datetime, status: str, message: str, now: datetime | None = None
    ) -> None:
        recorded = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO run_events(cutoff,status,recorded_at,message) VALUES(?,?,?,?)",
                (cutoff.astimezone(timezone.utc).isoformat(), status, recorded, message[:2000]),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def events(self) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT cutoff,status,recorded_at,message FROM run_events ORDER BY id"
            ).fetchall()
        finally:
            conn.close()
        return [
            {"cutoff": row[0], "status": row[1], "recorded_at": row[2], "message": row[3]}
            for row in rows
        ]

    def current(self, now: datetime | None = None) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT body FROM current_snapshot JOIN snapshots USING(run_id) "
                "WHERE singleton=1"
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        value = json.loads(row[0])
        asof = date.fromisoformat(value["decision_date"])
        today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
        stale_by_age = (today - asof).days > FRESHNESS_DAYS
        conn = self._connect()
        try:
            latest_event = conn.execute(
                "SELECT status FROM run_events ORDER BY cutoff DESC, id DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        stale = stale_by_age or (latest_event is not None and latest_event[0] == "failed")
        value["visibility_status"] = "stale" if stale else "available"
        return value

    def status(self, now: datetime | None = None) -> dict:
        snapshot = self.current(now)
        if snapshot is None:
            return {"status": "unavailable", "snapshot": None}
        return {"status": snapshot["visibility_status"], "snapshot": snapshot}


def materialize(
    provider: Provider, model: Model, store: SnapshotStore, now: datetime,
    policy: RunPolicy | None = None,
) -> dict:
    """Run one cutoff; failed inputs/model preserve the last valid publication."""
    if os.environ.get(PRIVATE_RUN_ENV) != "1":
        raise PermissionError(
            f"private scheduled run disabled; set {PRIVATE_RUN_ENV}=1 explicitly"
        )
    cutoff = utc_cutoff(now)
    policy = policy or RunPolicy()
    inputs = provider.load_as_of(cutoff)
    available = _parse_utc(inputs.available_at, "input available_at")
    captured = _parse_utc(inputs.captured_at, "input captured_at")
    if available > cutoff or captured > cutoff:
        raise InputUnavailableError("actual input availability/capture is later than cutoff")
    oldest = cutoff - timedelta(days=policy.max_input_age_days)
    if available < oldest or captured < oldest:
        raise InputUnavailableError("input availability/capture exceeds maximum age")
    if policy.require_pit_audit and inputs.audit_status != "pit-audited":
        raise InputUnavailableError("input audit_status must be 'pit-audited'")
    if policy.approved_versions is not None and model.version not in policy.approved_versions:
        raise ModelUnavailableError("model version is not approved by run policy")
    weights = model.infer(inputs)
    costs = model.costs
    _validate_costs(costs, "model.costs")
    identity = {
        "cutoff": cutoff.isoformat(),
        "model": MODEL,
        "variant": VARIANT,
        "version": model.version,
        "inputs": inputs.fingerprint,
    }
    run_id = hashlib.sha256(_canonical(identity).encode()).hexdigest()
    snapshot = {
        "run_id": run_id,
        "decision_date": cutoff.date().isoformat(),
        "cutoff": cutoff.isoformat(),
        "assets": list(ASSETS),
        "weights": weights,
        "model": MODEL,
        "variant": VARIANT,
        "model_version": model.version,
        "input_fingerprint": inputs.fingerprint,
        "input_available_at": inputs.available_at,
        "input_captured_at": inputs.captured_at,
        "input_audit_status": inputs.audit_status,
        "costs": dict(costs),
        "status": "valid",
    }
    validate(snapshot, cutoff)
    store.publish(snapshot)
    return snapshot


def run_once(
    provider: Provider,
    model: Model,
    store: SnapshotStore,
    now: datetime,
    alert: Callable[[datetime, Exception], None] | None = None,
    policy: RunPolicy | None = None,
) -> dict:
    """Materialize one weekly run, record failures, and alert the operator."""
    cutoff = utc_cutoff(now)
    try:
        snapshot = materialize(provider, model, store, now, policy)
    except Exception as exc:  # noqa: BLE001 - recorded job failure boundary
        try:
            store.record_event(cutoff, "failed", str(exc), now)
        except Exception:  # noqa: BLE001 - alerting must still run if storage fails
            LOGGER.exception("could not persist weekly portfolio failure event")
        LOGGER.error("weekly portfolio run failed for %s: %s", cutoff.isoformat(), exc)
        if alert is not None:
            try:
                alert(cutoff, exc)
            except Exception:  # noqa: BLE001 - never suppress the failed result
                LOGGER.exception("weekly portfolio failure alert callback failed")
        return {"status": "failed", "cutoff": cutoff.isoformat(), "error": str(exc)}
    store.record_event(cutoff, "published", snapshot["run_id"], now)
    return {"status": "published", "cutoff": cutoff.isoformat(), "snapshot": snapshot}


class ProductionAdapter:
    """Fail closed when no approved checkpoint/data has been provisioned."""

    version = "unavailable"
    costs = None

    def infer(self, inputs: Inputs) -> dict[str, float]:
        raise ModelUnavailableError(
            "PPO macro inference requires an externally provisioned and audited checkpoint "
            "and PIT inputs"
        )


class MissingProvider:
    """No provider/data mapping is committed; never fabricate a PIT snapshot."""

    def load_as_of(self, cutoff: datetime) -> Inputs:
        raise InputUnavailableError("no approved PIT market/macro provider is configured")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-private-run", action="store_true")
    parser.add_argument("--store", default="var/private_weekly_portfolio.sqlite3")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.status:
        store = SnapshotStore(args.store)
        print(json.dumps(store.status(), indent=2, sort_keys=True))
        return 0
    if args.enable_private_run:
        os.environ[PRIVATE_RUN_ENV] = "1"
    # No production provider/checkpoint is enabled without explicit provisioning.
    store = SnapshotStore(args.store)
    result = run_once(MissingProvider(), ProductionAdapter(), store, datetime.now(timezone.utc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
