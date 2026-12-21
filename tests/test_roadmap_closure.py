from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from crypto_sentiment_crawler.forward_ledger import ForwardLedger
from scripts.cpm_replay import evaluate_research_gates as gates
from scripts.cpm_replay.build_m2_snapshot_diagnostics import (
    _current_snapshot,
    build_diagnostics,
)
from scripts.cpm_replay.verify_portfolio_activation import verify
from scripts.cpm_replay.weekly_inference import SnapshotStore

ROOT = Path(__file__).resolve().parents[1]


def _snapshot():
    return {
        "run_id": "run-closure",
        "decision_date": "2025-01-03",
        "cutoff": "2025-01-03T00:10:00+00:00",
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": "2025-01-03T00:00:00+00:00",
        "input_captured_at": "2025-01-03T00:05:00+00:00",
        "input_audit_status": "pit-audited",
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    }


def test_research_gate_evaluator_is_provisional_and_never_claims_full_pass():
    report = gates.evaluate(n_boot=40)
    assert report["schema"] == "panicradar.research_gates.v1"
    assert report["provisional"] is True
    assert report["decision"] == "do_not_promote"
    assert report["strongest_validation_comparator"] in ("static", "equal", "mom", "btc", "eth")
    assert set(report["gates"]) == {
        "G1_materiality", "G2_cost_stress", "G3_risk_matched",
        "G4_robustness", "G5_multiple_testing", "G6_incrementality",
    }
    assert report["gates"]["G2_cost_stress"]["status"] == "insufficient_evidence"
    assert report["gates"]["G3_risk_matched"]["status"] == "insufficient_evidence"
    assert report["gates"]["G5_multiple_testing"]["status"] == "insufficient_evidence"
    assert gates._deflated_sharpe_p([0.01, -0.005, 0.02, 0.0, 0.013], 10) is not None


def test_research_gate_cli_outputs_json(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/cpm_replay/evaluate_research_gates.py"),
         "--boot-resamples", "20"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["decision"] == "do_not_promote"
    assert "G5_multiple_testing" in summary["failed_or_missing_gates"]


def test_m2_snapshot_diagnostics_and_store_read(tmp_path):
    snapshot = _snapshot()
    diagnostics = build_diagnostics(snapshot, "fixture")
    assert diagnostics["schema"] == "panicradar.recorded-diagnostics.v1"
    assert diagnostics["identity"]["model"] == "ppo_macro_wf_early"
    assert diagnostics["inputs"]["status"] == "recorded"
    assert diagnostics["inputs"]["input_audit_status"] == "pit-audited"
    assert diagnostics["allocation"]["assets"] == {"BTC": 0.5, "ETH": 0.3, "USD": 0.2}
    assert diagnostics["delta_from_prior_frame"]["status"] == "unavailable"
    assert diagnostics["seed_disagreement"]["status"] == "unavailable"

    path = tmp_path / "m2.sqlite"
    SnapshotStore(path).publish(snapshot)
    before = path.read_bytes()
    assert _current_snapshot(path)["run_id"] == snapshot["run_id"]
    assert path.read_bytes() == before

    bad = {**snapshot, "weights": {"BTC": 0.8, "ETH": 0.8, "USD": 0.0}}
    with pytest.raises(ValueError):
        build_diagnostics(bad, "fixture")
    with pytest.raises(ValueError):
        build_diagnostics({**snapshot, "status": "failed"}, "fixture")


def test_activation_verifier_fails_closed_without_external_artifacts(tmp_path):
    result = verify(now=datetime(2025, 1, 8, tzinfo=timezone.utc))
    assert result["activation_ready"] is False
    assert result["checks"]["captured_input"]["status"] == "missing"
    assert result["checks"]["scheduler"]["status"] == "manual_required"
    assert not (tmp_path / "anything").exists()


def test_activation_verifier_full_fixture_is_read_only(tmp_path):
    torch = pytest.importorskip("torch")
    from scripts.cpm_replay.m2_adapters import CHECKPOINT_SCHEMA, INPUT_SCHEMA
    from scripts.cpm_replay.macro_policy_adapter import CHECKPOINT_SCHEMA as MODEL_SCHEMA
    from scripts.cpm_replay.ppo_macro.ppo_lib import ActorCritic

    cutoff = "2025-01-03T00:10:00+00:00"
    payload = {
        "feature_set": "price+macro",
        "obs_dim": 41,
        "features": [0.0] * 38,
        "prev_weights": [1.0, 0.0, 0.0],
    }
    input_file = tmp_path / "inputs.json"
    input_file.write_text(json.dumps({
        "schema": INPUT_SCHEMA, "cutoff": cutoff, "available_at": cutoff,
        "captured_at": cutoff, "audit_status": "pit-audited", "payload": payload,
        "fingerprint": "sha256:" + hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest(),
    }))
    torch.manual_seed(3)
    model = ActorCritic(41, 64)
    checkpoint = tmp_path / "model.pt"
    torch.save({
        "schema": MODEL_SCHEMA, "feature_set": "price+macro", "obs_dim": 41,
        "ensemble": [{"state": model.state_dict(), "mu": [0.0] * 38, "sd": [1.0] * 38}],
    }, checkpoint)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "schema": CHECKPOINT_SCHEMA, "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro", "version": "approved-v1",
        "path": checkpoint.name,
        "sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
    }))
    store = tmp_path / "m2.sqlite"
    SnapshotStore(store).publish(_snapshot())
    ledger_path = tmp_path / "forward.sqlite"
    ForwardLedger(ledger_path).close()
    backup_path = tmp_path / "backup.sqlite"
    before = store.read_bytes(), ledger_path.read_bytes()
    result = verify(
        input_file=str(input_file), checkpoint_manifest=str(manifest),
        m2_store=str(store), forward_ledger=str(ledger_path),
        ledger_backup=str(backup_path),
        acknowledge_scheduler=True, acknowledge_alerting=True,
        acknowledge_backup_restore=True,
        now=datetime(2025, 1, 8, tzinfo=timezone.utc),
    )
    # Backup missing means not ready; verifier must still be read-only.
    assert result["activation_ready"] is False
    assert result["checks"]["ledger_backup"]["status"] == "missing"
    assert store.read_bytes() == before[0]
    assert ledger_path.read_bytes() == before[1]
    ForwardLedger(backup_path).close()
    ready = verify(
        input_file=str(input_file), checkpoint_manifest=str(manifest),
        m2_store=str(store), forward_ledger=str(ledger_path),
        ledger_backup=str(backup_path),
        acknowledge_scheduler=True, acknowledge_alerting=True,
        acknowledge_backup_restore=True,
        now=datetime(2025, 1, 8, tzinfo=timezone.utc),
    )
    assert ready["activation_ready"] is True
    assert ready["checks"]["adapter_inference"]["status"] == "pass"
    weekly = verify(
        phase="weekly",
        input_file=str(input_file), checkpoint_manifest=str(manifest),
        m2_store=str(store),
        acknowledge_scheduler=True, acknowledge_alerting=True,
        acknowledge_backup_restore=True,
        now=datetime(2025, 1, 8, tzinfo=timezone.utc),
    )
    assert weekly["activation_ready"] is True
    publish = verify(
        phase="publish",
        forward_ledger=str(ledger_path),
        acknowledge_scheduler=True, acknowledge_alerting=True,
        acknowledge_backup_restore=True,
        now=datetime(2025, 1, 8, tzinfo=timezone.utc),
    )
    assert publish["activation_ready"] is True


def test_cron_phases_fail_closed_and_scope_required_checks():
    from scripts.cpm_replay.verify_portfolio_activation import verify

    weekly = verify(
        phase="weekly",
        now=datetime(2025, 1, 8, tzinfo=timezone.utc),
    )
    assert weekly["phase"] == "weekly"
    assert weekly["activation_ready"] is False
    assert weekly["checks"]["captured_input"]["status"] == "missing"
    assert "m2_store" not in weekly["required_checks"]

    publish = verify(
        phase="publish",
        now=datetime(2025, 1, 8, tzinfo=timezone.utc),
    )
    assert publish["activation_ready"] is False
    assert publish["checks"]["forward_ledger"]["status"] == "missing"
    assert publish["checks"]["scheduler"]["status"] == "manual_required"

    with pytest.raises(ValueError):
        verify(phase="unknown")


def test_activation_verifier_rejects_late_capture_against_runner_cutoff(tmp_path):
    from scripts.cpm_replay.m2_adapters import INPUT_SCHEMA

    cutoff = "2025-01-03T00:10:00+00:00"
    payload = {
        "feature_set": "price+macro",
        "obs_dim": 41,
        "features": [0.0] * 38,
        "prev_weights": [1.0, 0.0, 0.0],
    }
    path = tmp_path / "inputs.json"
    path.write_text(json.dumps({
        "schema": INPUT_SCHEMA,
        "cutoff": cutoff,
        "available_at": cutoff,
        "captured_at": "2025-01-04T00:00:00+00:00",
        "audit_status": "pit-audited",
        "payload": payload,
        "fingerprint": "sha256:" + hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest(),
    }))
    result = verify(input_file=str(path), now=datetime(2025, 1, 8, tzinfo=timezone.utc))
    assert result["activation_ready"] is False
    assert result["checks"]["captured_input"]["status"] == "invalid"
