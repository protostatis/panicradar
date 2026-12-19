import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crypto_sentiment_crawler.dashboard.routes import router
from scripts.cpm_replay.weekly_inference import SnapshotStore


def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _snapshot(day: str, run_id: str = "run-weekly") -> dict:
    cutoff = f"{day}T00:00:00+00:00"
    return {
        "run_id": run_id,
        "decision_date": day,
        "cutoff": cutoff,
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "approved-v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": cutoff,
        "input_captured_at": cutoff,
        "input_audit_status": "pit-audited",
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    }


def test_unconfigured_and_missing_store_are_unavailable_without_creation(tmp_path, monkeypatch):
    monkeypatch.delenv("PANICRADAR_M2_STORE_PATH", raising=False)
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "unavailable"
    assert result["diagnostics"] is None

    target = tmp_path / "missing.sqlite"
    monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(target))
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "unavailable"
    assert not target.exists()


def test_current_snapshot_is_exposed_without_path_leak(tmp_path, monkeypatch):
    day = datetime.now(timezone.utc).date().isoformat()
    path = tmp_path / "m2.sqlite"
    SnapshotStore(path).publish(_snapshot(day))
    monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(path))
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "available"
    assert result["source"] == "weekly_inference"
    assert result["research_status"] == "paper_only"
    assert result["run_id"] == "run-weekly"
    assert result["model_version"] == "approved-v1"
    assert result["diagnostics"]["schema"] == "panicradar.recorded-diagnostics.v1"
    assert result["diagnostics"]["identity"]["model"] == "ppo_macro_wf_early"
    assert result["diagnostics"]["allocation"]["assets"] == {
        "BTC": 0.5,
        "ETH": 0.3,
        "USD": 0.2,
    }
    assert result["diagnostics"]["inputs"]["input_audit_status"] == "pit-audited"
    assert str(path) not in json.dumps(result)


def test_failed_latest_event_marks_snapshot_stale_but_keeps_values(tmp_path, monkeypatch):
    day = datetime.now(timezone.utc).date().isoformat()
    path = tmp_path / "m2.sqlite"
    store = SnapshotStore(path)
    snapshot = _snapshot(day)
    store.publish(snapshot)
    store.record_event(
        datetime.fromisoformat(snapshot["cutoff"]), "failed", "input unavailable",
        datetime.now(timezone.utc),
    )
    monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(path))
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "stale"
    assert result["stale_reason"] == "latest weekly run failed"
    assert result["diagnostics"]["allocation"]["assets"]["BTC"] == 0.5


def test_old_snapshot_is_stale_and_corrupt_store_is_unavailable(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    SnapshotStore(path).publish(_snapshot("2020-01-06"))
    monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(path))
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "stale"

    corrupt = tmp_path / "bad.sqlite"
    corrupt.write_text("not sqlite")
    monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(corrupt))
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "unavailable"
    assert result["diagnostics"] is None
    assert str(corrupt) not in json.dumps(result)


def test_store_is_readable_from_readonly_directory(tmp_path, monkeypatch):
    day = datetime.now(timezone.utc).date().isoformat()
    path = tmp_path / "m2.sqlite"
    SnapshotStore(path).publish(_snapshot(day))
    os.chmod(tmp_path, 0o555)
    try:
        monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(path))
        result = client().get("/api/portfolio/weekly-diagnostics").json()
        assert result["status"] == "available"
    finally:
        os.chmod(tmp_path, 0o755)


def test_recorded_preflight_failure_marks_previous_snapshot_stale(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    day = datetime.now(timezone.utc).date().isoformat()
    path = tmp_path / "m2.sqlite"
    SnapshotStore(path).publish(_snapshot(day))
    env = os.environ.copy()
    env["PANICRADAR_PRIVATE_RUN"] = "1"
    recorded = subprocess.run([
        sys.executable, str(root / "scripts/cpm_replay/record_weekly_failure.py"),
        "--store", str(path), "--message", "weekly activation preflight failed",
        "--now", datetime.now(timezone.utc).isoformat(),
    ], capture_output=True, text=True, cwd=root, env=env)
    assert recorded.returncode == 0, recorded.stdout + recorded.stderr
    monkeypatch.setenv("PANICRADAR_M2_STORE_PATH", str(path))
    result = client().get("/api/portfolio/weekly-diagnostics").json()
    assert result["status"] == "stale"
    assert result["stale_reason"] == "latest weekly run failed"
    assert result["diagnostics"]["allocation"]["assets"]["BTC"] == 0.5
