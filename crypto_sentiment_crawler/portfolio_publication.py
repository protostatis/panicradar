"""Explicit, fail-closed bridge from validated M2 snapshots to the M4 ledger."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Mapping

from .forward_ledger import ASSETS, ForwardLedger, LedgerError

SUPPORTED_MODELS = {("ppo_macro_wf_early", "early_yearly_walkforward_macro")}


def _timestamp(value: object, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise LedgerError(f"{label} must be a timezone-aware ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LedgerError(f"{label} must be a timezone-aware ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise LedgerError(f"{label} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _weights(value: object, label: str) -> dict[str, float]:
    if not isinstance(value, Mapping) or tuple(value) != ASSETS:
        raise LedgerError(f"{label} asset order must be BTC, ETH, USD")
    out: dict[str, float] = {}
    for asset in ASSETS:
        v = value[asset]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise LedgerError(f"{label} must contain finite nonnegative weights")
        out[asset] = float(v)
    if abs(sum(out.values()) - 1) > 1e-6:
        raise LedgerError(f"{label} weights must sum to one")
    return out


def publish_validated_snapshot(
    ledger: ForwardLedger,
    snapshot: dict[str, Any],
    *,
    published_at: str,
    window_start: str,
    window_end: str,
    benchmark: Mapping[str, float],
    previous_weights: Mapping[str, float],
    decision_id: str | None = None,
    input_cutoff: str | None = None,
    cost_rule: str | None = None,
) -> bool:
    """Publish one validated snapshot; no replay loading or outcome recording occurs."""
    if not isinstance(snapshot, dict) or snapshot.get("status") != "valid":
        raise LedgerError("snapshot status must be valid")
    model, variant = snapshot.get("model"), snapshot.get("variant")
    if (model, variant) not in SUPPORTED_MODELS:
        raise LedgerError("unsupported model/variant")
    run_id, version, decision_date = (
        snapshot.get("run_id"), snapshot.get("model_version"), snapshot.get("decision_date")
    )
    if not isinstance(run_id, str) or not run_id.strip():
        raise LedgerError("run_id is required")
    if not isinstance(version, str) or not version.strip():
        raise LedgerError("model_version is required")
    if not isinstance(decision_date, str) or not decision_date.strip():
        raise LedgerError("decision_date is required")
    fingerprint = snapshot.get("input_fingerprint")
    if not isinstance(fingerprint, str) or not fingerprint.strip():
        raise LedgerError("input_fingerprint is required")

    cutoff_value = input_cutoff if input_cutoff is not None else snapshot.get("cutoff")
    cutoff = _timestamp(cutoff_value, "input_cutoff")
    if cutoff.date().isoformat() != decision_date:
        raise LedgerError("decision_date must match input_cutoff UTC date")
    for field in ("input_available_at", "input_captured_at"):
        if _timestamp(snapshot.get(field), field) > cutoff:
            raise LedgerError(f"{field} is after input_cutoff")

    weights = _weights(snapshot.get("weights"), "weights")
    costs = snapshot.get("costs")
    if not isinstance(costs, dict):
        raise LedgerError("snapshot costs are required")
    bps = costs.get("cost_bps")
    if (
        isinstance(bps, bool)
        or not isinstance(bps, (int, float))
        or not math.isfinite(bps)
        or bps < 0
    ):
        raise LedgerError("cost_bps must be finite and nonnegative")
    snapshot_rule = costs.get("cost_rule")
    if not isinstance(snapshot_rule, str) or not snapshot_rule.strip():
        raise LedgerError("cost_rule is required")
    if cost_rule is not None and cost_rule != snapshot_rule:
        raise LedgerError("cost_rule does not match snapshot")

    pub, start, end = (_timestamp(published_at, "published_at"),
                       _timestamp(window_start, "window_start"),
                       _timestamp(window_end, "window_end"))
    identity = (
        f"{fingerprint}:{snapshot.get('input_available_at')}:{snapshot.get('input_captured_at')}"
    )
    if decision_id is None:
        material = [model, variant, run_id, decision_date, start.isoformat(), end.isoformat()]
        encoded = json.dumps(material, separators=(",", ":")).encode()
        decision_id = "m2-" + hashlib.sha256(encoded).hexdigest()
    if not isinstance(decision_id, str) or not decision_id.strip():
        raise LedgerError("decision_id must be nonempty")
    return ledger.publish(
        decision_id=decision_id, published_at=pub.isoformat(), model_version=version,
        run_id=run_id, weights=weights, benchmark=_weights(benchmark, "benchmark"),
        cost_bps=float(bps), cost_rule=snapshot_rule, input_cutoff=cutoff.isoformat(),
        input_identity=identity, window_start=start.isoformat(), window_end=end.isoformat(),
        previous_weights=_weights(previous_weights, "previous_weights"),
    )
