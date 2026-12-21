from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from scripts.cpm_replay.weekly_inference import (
    ASSETS,
    MODEL,
    VARIANT,
    Inputs,
    InputUnavailableError,
    ModelUnavailableError,
    RunPolicy,
    SnapshotStore,
    materialize,
    run_once,
    utc_cutoff,
    validate,
)

NOW = datetime(2026, 6, 18, tzinfo=timezone.utc)


class FakeProvider:
    def __init__(self, available_at=None, captured_at=None, fingerprint="sha256:fixture"):
        self.available_at = available_at
        self.captured_at = captured_at
        self.fingerprint = fingerprint

    def load_as_of(self, cutoff):
        return Inputs(
            self.available_at or cutoff.isoformat(),
            self.captured_at or cutoff.isoformat(),
            self.fingerprint,
            "reconstructed-not-pit",
            {"fixture": True},
        )


class FakeModel:
    version = "test-v1"
    costs = {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"}

    def infer(self, inputs):
        return dict(zip(ASSETS, (0.4, 0.3, 0.3)))


def _snapshot(cutoff, **overrides):
    base = {
        "model": MODEL,
        "variant": VARIANT,
        "decision_date": cutoff.date().isoformat(),
        "cutoff": cutoff.isoformat(),
        "assets": list(ASSETS),
        "weights": dict(zip(ASSETS, (0.4, 0.3, 0.3))),
        "model_version": "test-v1",
        "input_fingerprint": "sha256:fixture",
        "input_available_at": cutoff.isoformat(),
        "input_captured_at": cutoff.isoformat(),
        "costs": {"cost_bps": 10, "cost_rule": "10bps-per-unit-L1"},
    }
    base.update(overrides)
    return base


def test_materialization_is_idempotent_and_current(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    one = materialize(FakeProvider(), FakeModel(), store, NOW)
    two = materialize(FakeProvider(), FakeModel(), store, NOW)
    assert one == two
    assert store.current(NOW)["visibility_status"] == "available"
    assert store.current(datetime(2026, 7, 1, tzinfo=timezone.utc))["visibility_status"] == "stale"
    assert store.status(NOW)["status"] == "available"


def test_empty_store_is_explicitly_unavailable(tmp_path):
    store = SnapshotStore(tmp_path / "state.sqlite")
    assert store.current() is None
    assert store.status() == {"status": "unavailable", "snapshot": None}


def test_private_run_environment_gate(tmp_path, monkeypatch):
    monkeypatch.delenv("PANICRADAR_PRIVATE_RUN", raising=False)
    store = SnapshotStore(tmp_path / "state.sqlite")
    with pytest.raises(PermissionError):
        materialize(FakeProvider(), FakeModel(), store, NOW)


@pytest.mark.parametrize(
    "change",
    [
        {"weights": {"BTC": 1, "ETH": 0, "USD": float("nan")}},
        {"weights": {"BTC": -0.1, "ETH": 0.5, "USD": 0.6}},
        {"weights": {"BTC": 0.2, "ETH": 0.2, "USD": 0.2}},
        {"weights": {"ETH": 0.4, "BTC": 0.3, "USD": 0.3}},
        {"weights": {"BTC": True, "ETH": 0.0, "USD": 1.0}},
        {"assets": ["ETH", "BTC", "USD"]},
        {"model": "other"},
        {"variant": "other"},
        {"input_available_at": "2026-06-19T00:00:00+00:00"},
        {"input_available_at": "2026-06-18T00:00:00"},
        {"input_available_at": None},
        {"costs": None},
        {"costs": {"cost_bps": -1, "cost_rule": "x"}},
        {"costs": {"cost_bps": 10, "cost_rule": ""}},
        {"model_version": ""},
        {"input_fingerprint": ""},
        {"decision_date": "2026-06-17"},
    ],
)
def test_rejects_invalid_snapshot(change):
    cutoff = utc_cutoff(NOW)
    with pytest.raises(ValueError):
        validate(_snapshot(cutoff, **change), cutoff)


def test_naive_now_is_rejected():
    with pytest.raises(ValueError):
        utc_cutoff(datetime(2026, 6, 18, 12, 0, 0))


def test_failed_run_preserves_last_valid_and_records_alert(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    seeded = run_once(FakeProvider(), FakeModel(), store, NOW)
    expected = seeded["snapshot"]
    late = FakeProvider(available_at="2026-06-19T00:00:00+00:00")
    alerts = []
    result = run_once(
        late,
        FakeModel(),
        store,
        NOW,
        alert=lambda cutoff, error: alerts.append((cutoff, str(error))),
    )
    assert result["status"] == "failed"
    assert "later than cutoff" in result["error"]
    assert len(alerts) == 1
    assert store.current(NOW)["run_id"] == expected["run_id"]
    assert store.current(NOW)["visibility_status"] == "stale"
    assert store.status(NOW)["status"] == "stale"
    assert [event["status"] for event in store.events()] == ["published", "failed"]


def test_failed_first_run_demonstrates_unavailable_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    late = FakeProvider(available_at="2026-06-19T00:00:00+00:00")
    failed = run_once(late, FakeModel(), store, NOW)
    assert failed["status"] == "failed"
    assert store.status(NOW)["status"] == "unavailable"
    assert store.status(NOW)["snapshot"] is None
    recovered = run_once(FakeProvider(), FakeModel(), store, NOW)
    assert recovered["status"] == "published"
    assert store.status(NOW)["status"] == "available"
    assert [event["status"] for event in store.events()] == ["failed", "published"]


def test_invalid_model_output_is_recorded_and_preserves_last_valid(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")

    class BadModel(FakeModel):
        def infer(self, inputs):
            return {"BTC": 0.2, "ETH": 0.2, "USD": 0.2}

    expected = materialize(FakeProvider(), FakeModel(), store, NOW)
    result = run_once(FakeProvider(), BadModel(), store, NOW)
    assert result["status"] == "failed"
    assert "sum to one" in result["error"]
    assert store.current(NOW)["run_id"] == expected["run_id"]


def test_missing_provider_fails_closed_and_preserves_snapshot(tmp_path):
    store = SnapshotStore(tmp_path / "state.sqlite")

    class Missing:
        def load_as_of(self, cutoff):
            raise InputUnavailableError("no provider configured")

    result = run_once(Missing(), FakeModel(), store, NOW)
    assert result["status"] == "failed"
    assert store.status(NOW)["status"] == "unavailable"


def test_run_id_collision_and_identical_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    snapshot = materialize(FakeProvider(), FakeModel(), store, NOW)
    assert store.publish(snapshot) is False
    with pytest.raises(ValueError, match="collision"):
        store.publish({**snapshot, "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2}})


def test_same_cutoff_conflict_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    snapshot = materialize(FakeProvider(), FakeModel(), store, NOW)
    with pytest.raises(ValueError, match="same cutoff"):
        store.publish({**snapshot, "run_id": "other", "model_version": "test-v2"})
    assert store.current(NOW)["run_id"] == snapshot["run_id"]


def test_run_policy_gates_inputs_and_model(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    old = FakeProvider(available_at="2026-05-27T00:00:00+00:00")
    with pytest.raises(InputUnavailableError, match="maximum age"):
        materialize(old, FakeModel(), store, NOW)
    with pytest.raises(InputUnavailableError, match="pit-audited"):
        materialize(FakeProvider(), FakeModel(), store, NOW, RunPolicy(require_pit_audit=True))
    with pytest.raises(ModelUnavailableError, match="not approved"):
        materialize(FakeProvider(), FakeModel(), store, NOW, RunPolicy(approved_versions={"yes"}))


def test_run_policy_validation():
    with pytest.raises(ValueError):
        RunPolicy(max_input_age_days=-1)
    with pytest.raises(ValueError):
        RunPolicy(approved_versions=set())


def test_concurrent_identical_publish_is_atomic(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    snapshot = materialize(
        FakeProvider(), FakeModel(), SnapshotStore(tmp_path / "seed.sqlite"), NOW
    )
    path = tmp_path / "state.sqlite"
    SnapshotStore(path)

    def attempt(_):
        local = SnapshotStore(path)
        return local.publish(snapshot)

    # Each attempt uses its own connection; SQLite serializes the transaction.
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))
    assert sum(results) == 1
    assert SnapshotStore(path).current(NOW)["run_id"] == snapshot["run_id"]


def test_delayed_older_snapshot_does_not_regress_current(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    older_now = datetime(2026, 6, 18, tzinfo=timezone.utc)
    newer_now = datetime(2026, 6, 25, tzinfo=timezone.utc)
    newer = materialize(FakeProvider(), FakeModel(), store, newer_now)
    older = materialize(FakeProvider(), FakeModel(), store, older_now)
    assert older["run_id"] != newer["run_id"]
    assert store.current(newer_now)["run_id"] == newer["run_id"]


def test_older_failure_does_not_mark_newer_snapshot_stale(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    newer_now = datetime(2026, 6, 25, tzinfo=timezone.utc)
    older_now = datetime(2026, 6, 18, tzinfo=timezone.utc)
    run_once(FakeProvider(), FakeModel(), store, newer_now)
    late_old = FakeProvider(available_at="2026-06-19T00:00:00+00:00")
    failed = run_once(late_old, FakeModel(), store, older_now)
    assert failed["status"] == "failed"
    assert store.status(newer_now)["status"] == "available"


def test_legacy_snapshot_without_cutoff_retries_idempotently(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    snapshot = materialize(FakeProvider(), FakeModel(), store, NOW)
    legacy = {key: value for key, value in snapshot.items() if key != "cutoff"}
    legacy_store = SnapshotStore(tmp_path / "legacy.sqlite")
    assert legacy_store.publish(legacy)
    assert legacy_store.publish(snapshot) is False
    assert legacy_store.current(NOW)["run_id"] == snapshot["run_id"]
    # A substantive change to the same run ID is still rejected.
    with pytest.raises(ValueError, match="collision"):
        legacy_store.publish({**snapshot, "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2}})


def test_run_once_forwards_policy_and_records_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    alerts = []
    result = run_once(
        FakeProvider(),
        FakeModel(),
        store,
        NOW,
        alert=lambda cutoff, error: alerts.append(error),
        policy=RunPolicy(require_pit_audit=True, approved_versions={"approved-v1"}),
    )
    assert result["status"] == "failed"
    assert len(alerts) == 1
    assert "pit-audited" in result["error"]
    assert store.status(NOW)["status"] == "unavailable"
    assert [event["status"] for event in store.events()] == ["failed"]
