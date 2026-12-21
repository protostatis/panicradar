import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from scripts.cpm_replay.m2_adapters import (
    CHECKPOINT_SCHEMA,
    INPUT_SCHEMA,
    FileInputProvider,
    verify_checkpoint_manifest,
)
from scripts.cpm_replay.weekly_inference import (
    ASSETS,
    InputUnavailableError,
    SnapshotStore,
    materialize,
)

CUTOFF = datetime(2026, 6, 12, 0, 10, tzinfo=timezone.utc)


def _input(tmp_path, **changes):
    payload = {"prices": [1, 2]}
    body = {
        "schema": INPUT_SCHEMA,
        "cutoff": CUTOFF.isoformat(),
        "available_at": CUTOFF.isoformat(),
        "captured_at": CUTOFF.isoformat(),
        "audit_status": "pit-audited",
        "payload": payload,
        "fingerprint": "sha256:"
        + hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest(),
    }
    body.update(changes)
    path = tmp_path / "inputs.json"
    path.write_text(json.dumps(body))
    return path, body


def test_file_input_provider_and_materialize_idempotent(tmp_path, monkeypatch):
    path, _ = _input(tmp_path)
    provider = FileInputProvider(path)
    assert provider.load_as_of(CUTOFF).audit_status == "pit-audited"

    class Model:
        version = "test"
        costs = {"cost_bps": 1, "cost_rule": "fixture"}

        def infer(self, inputs):
            assert inputs.payload == {"prices": [1, 2]}
            return dict(zip(ASSETS, (0.4, 0.3, 0.3)))

    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    first = materialize(provider, Model(), store, datetime(2026, 6, 18, tzinfo=timezone.utc))
    second = materialize(provider, Model(), store, datetime(2026, 6, 18, tzinfo=timezone.utc))
    assert first == second
    assert store.current()["input_audit_status"] == "pit-audited"


@pytest.mark.parametrize(
    "changes,error",
    [
        ({"cutoff": "2026-06-08T00:00:00+00:00"}, InputUnavailableError),
        ({"fingerprint": "sha256:" + "0" * 64}, ValueError),
        ({"cutoff": "2026-06-15T00:00:00"}, ValueError),
    ],
)
def test_reject_bad_inputs(tmp_path, changes, error):
    path, _ = _input(tmp_path, **changes)
    with pytest.raises(error):
        FileInputProvider(path).load_as_of(CUTOFF)


def test_materialize_rejects_late_inputs(tmp_path, monkeypatch):
    path, _ = _input(tmp_path, available_at="2026-06-16T00:00:00+00:00")

    class Model:
        version = "test"
        costs = {"cost_bps": 1, "cost_rule": "fixture"}

        def infer(self, inputs):
            return dict(zip(ASSETS, (0.4, 0.3, 0.3)))

    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    with pytest.raises(InputUnavailableError):
        materialize(
            FileInputProvider(path),
            Model(),
            SnapshotStore(tmp_path / "late.sqlite"),
            datetime(2026, 6, 18, tzinfo=timezone.utc),
        )


def test_missing_and_malformed_input(tmp_path):
    with pytest.raises(InputUnavailableError):
        FileInputProvider(tmp_path / "absent").load_as_of(CUTOFF)
    path = tmp_path / "bad.json"
    path.write_text("{")
    with pytest.raises(ValueError):
        FileInputProvider(path).load_as_of(CUTOFF)
    path, body = _input(tmp_path)
    body["payload"] = {"v": float("nan")}
    path.write_text(json.dumps(body))
    with pytest.raises(ValueError):
        FileInputProvider(path).load_as_of(CUTOFF)


def test_checkpoint_manifest_relative_path(tmp_path):
    artifact = tmp_path / "model.bin"
    artifact.write_bytes(b"fixture")
    manifest_path = tmp_path / "manifest.json"
    manifest = {
        "schema": CHECKPOINT_SCHEMA,
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "version": "v1",
        "path": "model.bin",
        "sha256": hashlib.sha256(b"fixture").hexdigest(),
    }
    manifest_path.write_text(json.dumps(manifest))
    assert verify_checkpoint_manifest(manifest_path).path == artifact.resolve()
    for changes in ({"variant": "wrong"}, {"model": "wrong"}, {"sha256": "0" * 64}):
        manifest_path.write_text(json.dumps(manifest | changes))
        with pytest.raises(ValueError):
            verify_checkpoint_manifest(manifest_path)
    manifest_path.write_text("nope")
    with pytest.raises(ValueError):
        verify_checkpoint_manifest(manifest_path)


def test_checkpoint_missing_and_cli(tmp_path):
    path, _ = _input(tmp_path)
    result = subprocess.run(
        [sys.executable, "scripts/cpm_replay/m2_adapters.py", "--input-file", str(path)],
        capture_output=True,
        text=True,
    )
    assert (
        result.returncode == 0 and "fingerprint" in result.stdout and "prices" not in result.stdout
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/cpm_replay/m2_adapters.py",
            "--input-file",
            str(tmp_path / "none"),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    manifest = tmp_path / "missing.json"
    manifest.write_text(
        json.dumps(
            {
                "schema": CHECKPOINT_SCHEMA,
                "model": "ppo_macro_wf_early",
                "variant": "early_yearly_walkforward_macro",
                "version": "v1",
                "path": "gone",
                "sha256": "0" * 64,
            }
        )
    )
    with pytest.raises(ValueError):
        verify_checkpoint_manifest(manifest)
