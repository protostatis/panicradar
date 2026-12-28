from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "deploy" / "portfolio-weekly.sh"


def _fakebin(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    for name, body in {
        "docker": (
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$FAKE_DOCKER_LOG"\n'
            'if [ -n "${FAKE_DOCKER_FAIL_ON:-}" ] && '
            'printf "%s" "$*" | grep -q "$FAKE_DOCKER_FAIL_ON"; then exit 7; fi\n'
            "exit 0\n"
        ),
        "timeout": (
            "#!/bin/sh\n"
            "while [ \"$#\" -gt 0 ]; do\n"
            '  case "$1" in\n'
            "    -k|-s|--signal) shift 2 ;;\n"
            "    -*) shift ;;\n"
            "    *) shift; break ;;\n"
            "  esac\n"
            "done\n"
            'exec "$@"\n'
        ),
        "flock": "#!/bin/sh\nexit 0\n",
    }.items():
        path = bin_dir / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return bin_dir, log


def _paths(tmp_path):
    root = tmp_path / "portfolio"
    for sub in ("inputs", "checkpoint", "prices", "backups", "data"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    (root / "inputs" / "current.json").write_text("{}")
    (root / "checkpoint" / "manifest.json").write_text("{}")
    (root / "prices" / "current.json").write_text("{}")
    return root


def _config(tmp_path, root, *, enabled=1, publish=0, acks=1, allow_non_pit=0):
    config = tmp_path / "portfolio.env"
    lines = [
        f"PORTFOLIO_CRON_ENABLED={enabled}",
        f"PORTFOLIO_PUBLISH_ENABLED={publish}",
        f"PORTFOLIO_ACK_SCHEDULER={acks}",
        f"PORTFOLIO_ACK_ALERTING={acks}",
        f"PORTFOLIO_ACK_BACKUP_RESTORE={acks}",
        f"PORTFOLIO_ALLOW_NON_PIT_AUDIT={allow_non_pit}",
        f"PORTFOLIO_DATA_ROOT={root}",
        f"PORTFOLIO_DATA_DIR={root / 'data'}",
        "PORTFOLIO_INPUT_AUDIT_STATUS=owner-approved-reconstructed",
        f"PORTFOLIO_INPUT_FILE={root / 'inputs' / 'current.json'}",
        f"PORTFOLIO_CHECKPOINT_MANIFEST={root / 'checkpoint' / 'manifest.json'}",
        f"PORTFOLIO_M2_STORE={root / 'm2.sqlite'}",
        f"PORTFOLIO_FORWARD_LEDGER={root / 'forward.sqlite'}",
        f"PORTFOLIO_PRICE_FILE={root / 'prices' / 'current.json'}",
        f"PORTFOLIO_BACKUP_DIR={root / 'backups'}",
        "PORTFOLIO_BENCHMARK_JSON='{\"BTC\":0.6,\"ETH\":0.3,\"USD\":0.1}'",
        "PORTFOLIO_PREVIOUS_WEIGHTS_JSON='{\"BTC\":0,\"ETH\":0,\"USD\":1}'",
    ]
    config.write_text("\n".join(lines) + "\n")
    return config


def _run(tmp_path, config, mode, fakebin, log, *, fail_on=None):
    env = os.environ.copy()
    env.update({
        "PATH": f"{fakebin}:{env['PATH']}",
        "PORTFOLIO_CONFIG_FILE": str(config),
        "PORTFOLIO_LOCK_FILE": str(tmp_path / "portfolio-weekly.lock"),
        "PORTFOLIO_WORKER_IMAGE": "crypto-sentiment-crawler:current",
        "FAKE_DOCKER_LOG": str(log),
    })
    if fail_on:
        env["FAKE_DOCKER_FAIL_ON"] = fail_on
    return subprocess.run(["bash", str(WRAPPER), mode], env=env, capture_output=True, text=True)


def test_disabled_by_default_does_not_run_docker(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, enabled=0)
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode == 0
    assert "disabled" in result.stdout
    assert not log.exists()


def test_weekly_inference_and_optional_publish_args(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, publish=1)
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    weekly_preflight = calls.index("verify_portfolio_activation.py --phase weekly")
    assert calls.index("run_weekly_inference.py") > weekly_preflight
    assert "--input-file /app/portfolio/inputs/current.json" in calls
    assert "--acknowledge-backup-restore" in calls
    publish_preflight = calls.index("verify_portfolio_activation.py --phase publish")
    assert "--forward-ledger /app/portfolio/forward.sqlite" in calls
    assert calls.index("publish_forward_snapshot.py") > publish_preflight
    assert "PANICRADAR_PRIVATE_RUN=1" in calls
    assert "publish_forward_snapshot.py" in calls
    assert "--apply" in calls
    assert "--ledger /app/portfolio/forward.sqlite" in calls
    assert "--previous-weights" in calls
    assert "--published-at" not in calls and "--window-start" not in calls
    assert "PANICRADAR_CRON_PUBLISH=1" in calls
    assert "--benchmark {\"BTC\":0.6,\"ETH\":0.3,\"USD\":0.1}" in calls


def test_publish_window_and_previous_weights_can_be_automatic(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, publish=1)
    lines = [line for line in config.read_text().splitlines() if not line.startswith((
        "PORTFOLIO_PREVIOUS_WEIGHTS_JSON=", "PORTFOLIO_PUBLISHED_AT=",
        "PORTFOLIO_WINDOW_START=", "PORTFOLIO_WINDOW_END=",
    ))]
    config.write_text("\n".join(lines) + "\n")
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert "publish_forward_snapshot.py" in calls
    assert "--previous-weights" not in calls
    assert "--published-at" not in calls and "--window-end" not in calls


def test_enabled_cron_requires_operator_acknowledgements(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, acks=0)
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode != 0
    assert "acknowledgement" in result.stderr
    assert not log.exists()


def test_preflight_failure_blocks_inference(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, publish=0)
    result = _run(
        tmp_path, config, "weekly", fakebin, log,
        fail_on="verify_portfolio_activation.py",
    )
    assert result.returncode != 0
    calls = log.read_text()
    assert "verify_portfolio_activation.py --phase weekly" in calls
    assert "record_weekly_failure.py" in calls
    assert "--message weekly activation preflight failed" in calls
    assert "run_weekly_inference.py" not in calls


def test_outcomes_backup_and_publish_disabled_paths(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, publish=0)
    assert _run(tmp_path, config, "weekly", fakebin, log).returncode == 0
    assert "run_weekly_inference.py" in log.read_text()
    assert "publish_forward_snapshot.py" not in log.read_text()
    log.unlink()
    assert _run(tmp_path, config, "outcomes", fakebin, log).returncode == 0
    outcomes_calls = log.read_text()
    preflight_idx = outcomes_calls.index("verify_portfolio_activation.py --phase outcomes")
    prices_idx = outcomes_calls.index("build_forward_prices.py")
    eval_idx = outcomes_calls.index("evaluate_forward_outcomes.py")
    assert preflight_idx < prices_idx < eval_idx
    assert "--data-dir /app/portfolio/data" in outcomes_calls
    assert "--out /app/portfolio/prices/current.json" in outcomes_calls
    log.unlink()
    backup = _run(tmp_path, config, "backup", fakebin, log)
    assert backup.returncode == 0
    assert "nothing to back up" in backup.stdout
    assert "forward_ledger_admin.py backup" not in log.read_text()
    log.unlink()
    (root / "forward.sqlite").write_text("placeholder")
    assert _run(tmp_path, config, "backup", fakebin, log).returncode == 0
    assert "verify_portfolio_activation.py --phase backup" in log.read_text()
    assert "forward_ledger_admin.py backup" in log.read_text()


def test_paths_outside_data_root_fail_closed(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root)
    lines = config.read_text().replace(
        f"PORTFOLIO_INPUT_FILE={root / 'inputs' / 'current.json'}",
        "PORTFOLIO_INPUT_FILE=/tmp/outside.json",
    )
    config.write_text(lines)
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode != 0


def test_deploy_wiring_is_disabled_by_default_and_mounts_ledger():
    example = (ROOT / "deploy" / "portfolio.env.example").read_text()
    assert "PORTFOLIO_CRON_ENABLED=0" in example
    assert "PORTFOLIO_PUBLISH_ENABLED=0" in example
    release = (ROOT / "deploy" / "release.sh").read_text()
    assert "portfolio-weekly.sh input" in release
    assert "portfolio-weekly.sh weekly" in release
    assert "portfolio-weekly.sh outcomes" in release
    assert "portfolio-weekly.sh backup" in release
    assert "PANICRADAR_FORWARD_LEDGER_PATH=/app/portfolio/forward.sqlite" in release
    assert "PANICRADAR_M2_STORE_PATH=/app/portfolio/m2.sqlite" in release
    assert "PORTFOLIO_ACK_SCHEDULER=0" in example
    assert "PORTFOLIO_ALLOW_NON_PIT_AUDIT=0" in example
    ignore = (ROOT / ".dockerignore").read_text()
    assert "scripts/cpm_replay/out/" in ignore
    assert "scripts/cpm_replay/ppo_macro/runs/" in ignore
    assert "scripts/cpm_replay/\n" not in ignore


def test_publication_cli_derives_previous_weights_after_first_decision(tmp_path):
    import json
    import sys

    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from scripts.cpm_replay.weekly_inference import SnapshotStore

    store_path = tmp_path / "m2.sqlite"
    ledger_path = tmp_path / "forward.sqlite"
    store = SnapshotStore(store_path)

    def snapshot(date, run):
        return {
            "run_id": run,
            "decision_date": date,
            "cutoff": f"{date}T00:00:00+00:00",
            "assets": ["BTC", "ETH", "USD"],
            "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
            "model": "ppo_macro_wf_early",
            "variant": "early_yearly_walkforward_macro",
            "model_version": "v1",
            "input_fingerprint": "sha256:input",
            "input_available_at": f"{date}T00:00:00+00:00",
            "input_captured_at": f"{date}T00:00:00+00:00",
            "input_audit_status": "pit-audited",
            "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
            "status": "valid",
        }

    base_args = [
        "--store", str(store_path), "--ledger", str(ledger_path),
        "--benchmark", json.dumps({"BTC": 0.6, "ETH": 0.3, "USD": 0.1}),
        "--apply",
    ]
    assert store.publish(snapshot("2026-12-14", "run-1"))
    first = subprocess.run(
        [sys.executable, str(ROOT / "scripts/cpm_replay/publish_forward_snapshot.py"),
         *base_args, "--previous-weights", json.dumps({"BTC": 0, "ETH": 0, "USD": 1}),
         "--published-at", "2026-12-14T00:05:00Z",
         "--window-start", "2026-12-14T00:06:00Z",
         "--window-end", "2026-12-21T00:05:00Z"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert first.returncode == 0, first.stderr
    assert store.publish(snapshot("2026-12-21", "run-2"))
    second = subprocess.run(
        [sys.executable, str(ROOT / "scripts/cpm_replay/publish_forward_snapshot.py"),
         *base_args, "--published-at", "2026-12-21T00:05:00Z",
         "--window-start", "2026-12-21T00:06:00Z",
         "--window-end", "2026-12-28T00:05:00Z"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert second.returncode == 0, second.stderr
    ledger = ForwardLedger(ledger_path)
    try:
        decisions = ledger.list_decisions()
        assert len(decisions) == 2
        assert decisions[1]["previous_weights"] == {"BTC": 0.5, "ETH": 0.3, "USD": 0.2}
    finally:
        ledger.close()


def test_forward_ledger_is_readable_from_readonly_directory(tmp_path):
    import os
    import sqlite3

    from crypto_sentiment_crawler.forward_ledger import ForwardLedger

    path = tmp_path / "ledger.sqlite"
    db = ForwardLedger(path)
    db.publish(
        decision_id="ro-1",
        published_at="2026-12-15T00:05:00Z",
        model_version="v1",
        run_id="run-ro",
        weights={"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        benchmark={"BTC": 0.6, "ETH": 0.3, "USD": 0.1},
        cost_bps=10,
        cost_rule="10bps-per-unit-L1",
        input_cutoff="2026-12-14T00:00:00Z",
        input_identity="sha256:ro",
        window_start="2026-12-15T00:06:00Z",
        window_end="2026-12-22T00:05:00Z",
    )
    db.close()
    os.chmod(tmp_path, 0o555)
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            count = conn.execute("SELECT COUNT(*) FROM published_decisions").fetchone()[0]
        finally:
            conn.close()
        assert count == 1
    finally:
        os.chmod(tmp_path, 0o755)


def test_publication_retry_for_same_m2_run_is_idempotent(tmp_path):
    import json
    import sys

    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from scripts.cpm_replay.weekly_inference import SnapshotStore

    store_path = tmp_path / "m2.sqlite"
    ledger_path = tmp_path / "forward.sqlite"
    store = SnapshotStore(store_path)
    snapshot = {
        "run_id": "run-retry",
        "decision_date": "2026-12-21",
        "cutoff": "2026-12-21T00:00:00+00:00",
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": "2026-12-21T00:00:00+00:00",
        "input_captured_at": "2026-12-21T00:00:00+00:00",
        "input_audit_status": "pit-audited",
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    }
    store.publish(snapshot)
    base = [
        sys.executable, str(ROOT / "scripts/cpm_replay/publish_forward_snapshot.py"),
        "--store", str(store_path), "--ledger", str(ledger_path),
        "--benchmark", json.dumps({"BTC": 0.6, "ETH": 0.3, "USD": 0.1}),
        "--previous-weights", json.dumps({"BTC": 0, "ETH": 0, "USD": 1}),
        "--apply",
    ]
    first = subprocess.run([
        *base, "--published-at", "2026-12-21T00:05:00Z",
        "--window-start", "2026-12-21T00:06:00Z", "--window-end", "2026-12-28T00:05:00Z",
    ], capture_output=True, text=True, cwd=ROOT)
    assert first.returncode == 0, first.stderr
    second = subprocess.run([
        *base, "--published-at", "2026-12-21T00:06:00Z",
        "--window-start", "2026-12-21T00:07:00Z", "--window-end", "2026-12-28T00:06:00Z",
    ], capture_output=True, text=True, cwd=ROOT)
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["status"] == "already-published"
    ledger = ForwardLedger(ledger_path)
    try:
        assert len(ledger.list_decisions()) == 1
    finally:
        ledger.close()


def test_publication_cli_automatic_window_is_future_friday(tmp_path):
    import json
    import sys
    from datetime import datetime, timedelta, timezone

    from crypto_sentiment_crawler.forward_ledger import ForwardLedger
    from scripts.cpm_replay.publish_forward_snapshot import resolve_publication_window
    from scripts.cpm_replay.weekly_inference import SnapshotStore

    published, start, end = resolve_publication_window(
        cutoff="2026-12-18T00:10:00+00:00",
        now=datetime(2026, 12, 18, 0, 15, tzinfo=timezone.utc),
    )
    pub_dt = datetime.fromisoformat(published)
    start_dt = datetime.fromisoformat(start)
    end_dt = datetime.fromisoformat(end)
    assert start_dt.weekday() == 4 and start_dt.hour == 0 and start_dt.minute == 10
    assert (start_dt - pub_dt).total_seconds() >= 24 * 3600
    assert end_dt - start_dt == timedelta(days=7)
    assert start == "2026-12-25T00:10:00+00:00"
    assert end == "2027-01-01T00:10:00+00:00"
    import pytest
    with pytest.raises(ValueError, match="deadline passed"):
        resolve_publication_window(
            cutoff="2026-12-18T00:10:00+00:00",
            now=datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc),
        )
    with pytest.raises(ValueError, match="Friday"):
        resolve_publication_window(
            cutoff="2026-12-21T00:00:00+00:00",
            now=datetime(2026, 12, 21, 0, 15, tzinfo=timezone.utc),
        )

    store_path = tmp_path / "m2.sqlite"
    ledger_path = tmp_path / "forward.sqlite"
    SnapshotStore(store_path).publish({
        "run_id": "run-auto",
        "decision_date": "2026-12-18",
        "cutoff": "2026-12-18T00:10:00+00:00",
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": "2026-12-18T00:00:00+00:00",
        "input_captured_at": "2026-12-18T00:05:00+00:00",
        "input_audit_status": "pit-audited",
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    })
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/cpm_replay/publish_forward_snapshot.py"),
        "--store", str(store_path), "--ledger", str(ledger_path),
        "--benchmark", json.dumps({"BTC": 0.6, "ETH": 0.3, "USD": 0.1}),
        "--previous-weights", json.dumps({"BTC": 0, "ETH": 0, "USD": 1}),
        "--published-at", "2026-12-18T00:15:00Z", "--apply",
    ], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr
    ledger = ForwardLedger(ledger_path)
    try:
        decision = ledger.list_decisions()[0]
        assert decision["window_start"] == "2026-12-25T00:10:00+00:00"
        assert decision["window_end"] == "2027-01-01T00:10:00+00:00"
        assert decision["published_at"] < decision["window_start"]
    finally:
        ledger.close()


def test_cron_publication_rejects_timing_overrides(tmp_path):
    import json
    import sys

    from scripts.cpm_replay.weekly_inference import SnapshotStore

    store_path = tmp_path / "m2.sqlite"
    ledger_path = tmp_path / "forward.sqlite"
    SnapshotStore(store_path).publish({
        "run_id": "run-override",
        "decision_date": "2026-12-21",
        "cutoff": "2026-12-21T00:00:00+00:00",
        "assets": ["BTC", "ETH", "USD"],
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro",
        "model_version": "v1",
        "input_fingerprint": "sha256:input",
        "input_available_at": "2026-12-21T00:00:00+00:00",
        "input_captured_at": "2026-12-21T00:00:00+00:00",
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
        "status": "valid",
    })
    env = os.environ.copy()
    env["PANICRADAR_CRON_PUBLISH"] = "1"
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/cpm_replay/publish_forward_snapshot.py"),
        "--store", str(store_path), "--ledger", str(ledger_path),
        "--benchmark", json.dumps({"BTC": 0.6, "ETH": 0.3, "USD": 0.1}),
        "--previous-weights", json.dumps({"BTC": 0, "ETH": 0, "USD": 1}),
        "--published-at", "2026-12-21T00:15:00Z", "--apply",
    ], capture_output=True, text=True, cwd=ROOT, env=env)
    assert result.returncode != 0
    assert "timing overrides" in result.stdout
    assert not ledger_path.exists()


def test_cron_config_rejects_timing_overrides(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, publish=1)
    config.write_text(config.read_text() + "PORTFOLIO_WINDOW_START=2026-12-21T00:06:00Z\n")
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode != 0
    assert "not allowed in cron config" in result.stderr
    assert "run_weekly_inference.py" not in log.read_text()
    assert "publish_forward_snapshot.py" not in log.read_text()


def test_input_mode_builds_upcoming_snapshot(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, allow_non_pit=1)
    result = _run(tmp_path, config, "input", fakebin, log)
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert "build_weekly_input.py" in calls
    assert "--data-dir /app/portfolio/data" in calls
    assert "--out /app/portfolio/inputs/current.json" in calls
    assert "--audit-status owner-approved-reconstructed" in calls
    assert "--schedule upcoming" in calls
    assert "verify_portfolio_activation.py" not in calls


def test_weekly_non_pit_override_passes_flags(tmp_path):
    fakebin, log = _fakebin(tmp_path)
    root = _paths(tmp_path)
    config = _config(tmp_path, root, publish=0, allow_non_pit=1)
    result = _run(tmp_path, config, "weekly", fakebin, log)
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert "verify_portfolio_activation.py --phase weekly" in calls
    assert "--allow-non-pit-audit" in calls
    assert "run_weekly_inference.py" in calls
    assert calls.count("--allow-non-pit-audit") >= 2
