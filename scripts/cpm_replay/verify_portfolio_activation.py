#!/usr/bin/env python3
"""Read-only preflight for activating the private portfolio pipeline.

The verifier checks supplied local artifacts and reports missing or invalid
inputs. It never starts a scheduler, publishes a decision, or modifies files.
Manual gates require explicit operator acknowledgement and are not validated
as true by this tool.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

try:
    from .forward_ledger_admin import verify as verify_ledger
    from .m2_adapters import FileInputProvider, verify_checkpoint_manifest
    from .macro_policy_adapter import MacroPolicyAdapter
    from .weekly_inference import RunPolicy, _parse_utc, utc_cutoff
except ImportError:
    from forward_ledger_admin import verify as verify_ledger
    from m2_adapters import FileInputProvider, verify_checkpoint_manifest
    from macro_policy_adapter import MacroPolicyAdapter
    from weekly_inference import RunPolicy, _parse_utc, utc_cutoff


def _result(status, **details):
    return {"status": status, **details}


def _check_m2_store(path: Path, now: datetime):
    if not path.is_file():
        return _result("missing", reason="M2 snapshot store does not exist")
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=2)
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        required = {"snapshots", "current_snapshot", "run_events"}
        if not required <= tables:
            return _result("invalid", reason="M2 store is missing required tables")
        row = conn.execute(
            "SELECT body FROM current_snapshot JOIN snapshots USING(run_id) WHERE singleton=1"
        ).fetchone()
        latest = conn.execute(
            "SELECT status FROM run_events ORDER BY cutoff DESC, id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return _result("unavailable", reason="no published M2 snapshot")
        snapshot = json.loads(row[0])
        asof = date.fromisoformat(snapshot["decision_date"])
        stale = (
            (now.astimezone(timezone.utc).date() - asof).days > 9
            or (latest is not None and latest[0] == "failed")
        )
        return _result(
            "stale" if stale else "available",
            decision_date=snapshot.get("decision_date"),
            run_id=snapshot.get("run_id"),
            model_version=snapshot.get("model_version"),
            input_audit_status=snapshot.get("input_audit_status"),
        )
    finally:
        conn.close()


def _check_ledger(path: Path):
    if not path.is_file():
        return _result("missing", reason="forward ledger does not exist")
    try:
        verified = verify_ledger(path)
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            decisions = conn.execute("SELECT COUNT(*) FROM published_decisions").fetchone()[0]
            outcomes = conn.execute("SELECT COUNT(*) FROM outcome_events").fetchone()[0]
        finally:
            conn.close()
        return _result(
            "pass",
            integrity=verified["integrity"],
            decisions=decisions,
            outcomes=outcomes,
        )
    except Exception as exc:
        return _result("invalid", reason=str(exc))


PHASES = ("activation", "weekly", "publish", "outcomes", "backup")
PHASE_REQUIRED_CHECKS = {
    "activation": (
        "captured_input",
        "checkpoint_manifest",
        "adapter_inference",
        "m2_store",
        "forward_ledger",
        "ledger_backup",
        "scheduler",
        "alerting",
        "backup_restore_drill",
    ),
    "weekly": (
        "captured_input",
        "checkpoint_manifest",
        "adapter_inference",
        "scheduler",
        "alerting",
        "backup_restore_drill",
    ),
    "publish": (
        "forward_ledger",
        "scheduler",
        "alerting",
        "backup_restore_drill",
    ),
    "outcomes": (
        "forward_ledger",
        "scheduler",
        "alerting",
        "backup_restore_drill",
    ),
    "backup": (
        "forward_ledger",
        "scheduler",
        "alerting",
        "backup_restore_drill",
    ),
}


def verify(
    *,
    phase: str = "activation",
    input_file: str | None = None,
    checkpoint_manifest: str | None = None,
    m2_store: str | None = None,
    forward_ledger: str | None = None,
    ledger_backup: str | None = None,
    acknowledge_scheduler: bool = False,
    acknowledge_alerting: bool = False,
    acknowledge_backup_restore: bool = False,
    allow_non_pit_audit: bool = False,
    now: datetime | None = None,
):
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    checks = {
        "captured_input": _result("missing", reason="--input-file not supplied"),
        "checkpoint_manifest": _result("missing", reason="--checkpoint-manifest not supplied"),
        "adapter_inference": _result("missing", reason="input and checkpoint not both supplied"),
        "m2_store": _check_m2_store(Path(m2_store), now)
        if m2_store
        else _result("missing", reason="--m2-store not supplied"),
        "forward_ledger": _check_ledger(Path(forward_ledger))
        if forward_ledger
        else _result("missing", reason="--forward-ledger not supplied"),
        "ledger_backup": _check_ledger(Path(ledger_backup))
        if ledger_backup
        else _result("missing", reason="--ledger-backup not supplied"),
        "scheduler": _result(
            "manual_acknowledged" if acknowledge_scheduler else "manual_required",
            reason="operator schedule/alert configuration is not verifiable from files",
        ),
        "alerting": _result(
            "manual_acknowledged" if acknowledge_alerting else "manual_required",
            reason="operator alert channel is not verifiable from files",
        ),
        "backup_restore_drill": _result(
            "manual_acknowledged" if acknowledge_backup_restore else "manual_required",
            reason="restore drill requires operator evidence outside this preflight",
        ),
    }
    input_cutoff = None
    inputs_loaded = None
    if input_file:
        try:
            provider = FileInputProvider(input_file)
            cutoff = utc_cutoff(now)
            inputs = provider.load_as_of(cutoff)
            available = _parse_utc(inputs.available_at, "available_at")
            captured = _parse_utc(inputs.captured_at, "captured_at")
            policy = RunPolicy()
            oldest = cutoff - timedelta(days=policy.max_input_age_days)
            if available > cutoff or captured > cutoff:
                raise ValueError("input availability/capture is later than cutoff")
            if available < oldest or captured < oldest:
                raise ValueError("input exceeds maximum freshness age")
            acceptable_audit = {"pit-audited"}
            if allow_non_pit_audit:
                acceptable_audit.add("owner-approved-reconstructed")
            if inputs.audit_status not in acceptable_audit:
                if allow_non_pit_audit:
                    raise ValueError(
                        "audit_status must be pit-audited or owner-approved-reconstructed"
                    )
                raise ValueError("audit_status must be pit-audited")
            input_cutoff = cutoff
            inputs_loaded = inputs
            checks["captured_input"] = _result(
                "pass",
                cutoff=cutoff.isoformat(),
                audit_status=inputs.audit_status,
                fingerprint=inputs.fingerprint,
            )
        except Exception as exc:
            checks["captured_input"] = _result("invalid", reason=str(exc))
    if checkpoint_manifest:
        try:
            item = verify_checkpoint_manifest(checkpoint_manifest)
            checks["checkpoint_manifest"] = _result(
                "pass",
                model=item.model,
                variant=item.variant,
                version=item.version,
                sha256=item.sha256,
            )
        except Exception as exc:
            checks["checkpoint_manifest"] = _result("invalid", reason=str(exc))
    if (
        checks["captured_input"]["status"] == "pass"
        and checks["checkpoint_manifest"]["status"] == "pass"
    ):
        try:
            assert inputs_loaded is not None and input_cutoff is not None
            weights = MacroPolicyAdapter(checkpoint_manifest).infer(inputs_loaded)
            checks["adapter_inference"] = _result("pass", weights=weights)
        except Exception as exc:
            checks["adapter_inference"] = _result("invalid", reason=str(exc))
    required = PHASE_REQUIRED_CHECKS[phase]
    accepted = {"pass", "manual_acknowledged"}
    if phase == "activation":
        accepted.add("available")
    ready = all(checks[name]["status"] in accepted for name in required)
    if phase == "weekly" and checks["m2_store"]["status"] == "invalid":
        ready = False
    return {
        "schema": "panicradar.activation_readiness.v1",
        "phase": phase,
        "activation_ready": ready,
        "required_checks": list(required),
        "checks": checks,
        "note": (
            "Read-only preflight; manual acknowledgements are attestations, not independent "
            "validation."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=PHASES, default="activation")
    parser.add_argument("--input-file")
    parser.add_argument("--checkpoint-manifest")
    parser.add_argument("--m2-store")
    parser.add_argument("--forward-ledger")
    parser.add_argument("--ledger-backup")
    parser.add_argument("--acknowledge-scheduler", action="store_true")
    parser.add_argument("--acknowledge-alerting", action="store_true")
    parser.add_argument("--acknowledge-backup-restore", action="store_true")
    parser.add_argument("--allow-non-pit-audit", action="store_true")
    parser.add_argument("--now")
    args = parser.parse_args()
    try:
        now = _parse_utc(args.now, "now") if args.now else datetime.now(timezone.utc)
        result = verify(
            phase=args.phase,
            input_file=args.input_file,
            checkpoint_manifest=args.checkpoint_manifest,
            m2_store=args.m2_store,
            forward_ledger=args.forward_ledger,
            ledger_backup=args.ledger_backup,
            acknowledge_scheduler=args.acknowledge_scheduler,
            acknowledge_alerting=args.acknowledge_alerting,
            acknowledge_backup_restore=args.acknowledge_backup_restore,
            allow_non_pit_audit=args.allow_non_pit_audit,
            now=now,
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["activation_ready"] else 1
    except Exception as exc:
        print(json.dumps({"activation_ready": False, "error": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
