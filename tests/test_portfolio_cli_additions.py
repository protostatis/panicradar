from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/cpm_replay" / script), *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_forward_ledger_admin_init_verify_backup(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.sqlite"
    assert _run("forward_ledger_admin.py", "init", "--ledger", str(ledger)).returncode == 0
    status = _run("forward_ledger_admin.py", "status", "--ledger", str(ledger))
    assert json.loads(status.stdout) == {"decisions": 0, "outcomes": 0}
    backup = tmp_path / "backup.sqlite"
    assert (
        _run(
            "forward_ledger_admin.py", "backup", "--ledger", str(ledger), "--out", str(backup)
        ).returncode
        == 0
    )
    refused = _run(
        "forward_ledger_admin.py", "backup", "--ledger", str(ledger), "--out", str(backup)
    )
    assert refused.returncode == 1


def test_private_inference_cli_requires_opt_in(tmp_path: Path) -> None:
    result = _run(
        "run_weekly_inference.py",
        "--input-file",
        str(tmp_path / "inputs.json"),
        "--checkpoint-manifest",
        str(tmp_path / "manifest.json"),
        "--store",
        str(tmp_path / "store.sqlite"),
    )
    assert result.returncode != 0


def test_macro_adapter_imports_without_torch() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "macro_policy_adapter", ROOT / "scripts/cpm_replay/macro_policy_adapter.py"
    )
    assert spec is not None and spec.loader is not None


def test_macro_adapter_runs_manifest_approved_checkpoint(tmp_path: Path) -> None:
    import hashlib

    import pytest

    torch = pytest.importorskip("torch")
    from scripts.cpm_replay.m2_adapters import CHECKPOINT_SCHEMA as MANIFEST_SCHEMA
    from scripts.cpm_replay.macro_policy_adapter import (
        CHECKPOINT_SCHEMA,
        MacroPolicyAdapter,
    )
    from scripts.cpm_replay.ppo_macro.ppo_lib import ActorCritic
    from scripts.cpm_replay.weekly_inference import MODEL, VARIANT, Inputs

    torch.manual_seed(9)
    model = ActorCritic(41, 64)
    checkpoint = tmp_path / "model.pt"
    torch.save(
        {
            "schema": CHECKPOINT_SCHEMA,
            "feature_set": "price+macro",
            "obs_dim": 41,
            "ensemble": [{"state": model.state_dict(), "mu": [0.0] * 38, "sd": [1.0] * 38}],
        },
        checkpoint,
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema": MANIFEST_SCHEMA,
                "model": MODEL,
                "variant": VARIANT,
                "version": "approved-test-v1",
                "path": checkpoint.name,
                "sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    adapter = MacroPolicyAdapter(str(manifest))
    result = adapter.infer(
        Inputs(
            "2025-01-06T00:00:00Z",
            "2025-01-06T00:00:00Z",
            "test",
            "pit-audited",
            {
                "feature_set": "price+macro",
                "obs_dim": 41,
                "features": [0.0] * 38,
                "prev_weights": [1.0, 0.0, 0.0],
            },
        )
    )
    assert tuple(result) == ("BTC", "ETH", "USD")
    assert abs(sum(result.values()) - 1) < 1e-8
    assert adapter.version == "approved-test-v1"


def test_publication_cli_dry_run_and_apply(tmp_path: Path) -> None:
    from scripts.cpm_replay.weekly_inference import SnapshotStore

    store_path = tmp_path / "m2.sqlite"
    snapshot = {
        "run_id": "run-cli",
        "decision_date": "2026-12-14",
        "cutoff": "2026-12-14T00:00:00+00:00",
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": "2026-12-14T00:00:00Z",
        "input_captured_at": "2026-12-14T00:00:00Z",
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    }
    SnapshotStore(store_path).publish(snapshot)
    ledger_path = tmp_path / "forward.sqlite"
    args = (
        "--store",
        str(store_path),
        "--ledger",
        str(ledger_path),
        "--benchmark",
        '{"BTC":0.5,"ETH":0.5,"USD":0}',
        "--previous-weights",
        '{"BTC":0,"ETH":0,"USD":1}',
        "--published-at",
        "2026-12-15T00:00:00Z",
        "--window-start",
        "2026-12-15T00:00:00Z",
        "--window-end",
        "2026-12-22T00:00:00Z",
    )
    dry = _run("publish_forward_snapshot.py", *args)
    assert dry.returncode == 0
    assert not ledger_path.exists()
    applied = _run("publish_forward_snapshot.py", *args, "--apply")
    assert applied.returncode == 0
    from crypto_sentiment_crawler.forward_ledger import ForwardLedger

    ledger = ForwardLedger(ledger_path)
    try:
        assert len(ledger.list_decisions()) == 1
    finally:
        ledger.close()


def test_private_run_records_checkpoint_init_failure(tmp_path: Path) -> None:
    import hashlib
    import os

    from scripts.cpm_replay.m2_adapters import INPUT_SCHEMA
    from scripts.cpm_replay.weekly_inference import SnapshotStore

    cutoff = "2025-01-06T00:00:00+00:00"
    payload = {
        "feature_set": "price+macro",
        "obs_dim": 41,
        "features": [0.0] * 38,
        "prev_weights": [1.0, 0.0, 0.0],
    }
    input_file = tmp_path / "inputs.json"
    input_file.write_text(
        json.dumps(
            {
                "schema": INPUT_SCHEMA,
                "cutoff": cutoff,
                "available_at": cutoff,
                "captured_at": cutoff,
                "audit_status": "pit-audited",
                "payload": payload,
                "fingerprint": "sha256:"
                + hashlib.sha256(
                    json.dumps(
                        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
                    ).encode()
                ).hexdigest(),
            }
        )
    )
    missing_manifest = tmp_path / "missing.json"
    store_path = tmp_path / "store.sqlite"
    store = SnapshotStore(store_path)
    valid = {
        "run_id": "prior-valid",
        "decision_date": "2025-01-06",
        "cutoff": cutoff,
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": cutoff,
        "input_captured_at": cutoff,
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    }
    assert store.publish(valid)
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/cpm_replay/run_weekly_inference.py"),
            "--input-file",
            str(input_file),
            "--checkpoint-manifest",
            str(missing_manifest),
            "--store",
            str(store_path),
            "--now",
            "2025-01-08T00:00:00Z",
        ],
        cwd=ROOT,
        env={**os.environ, "PANICRADAR_PRIVATE_RUN": "1"},
        text=True,
        capture_output=True,
    )
    assert result.returncode == 1
    assert [e["status"] for e in store.events()] == ["failed"]
    current = store.current()
    assert current["run_id"] == "prior-valid"
    assert current["visibility_status"] == "stale"
