from datetime import datetime, timezone

import pytest

from scripts.cpm_replay.weekly_inference import (
    ASSETS,
    Inputs,
    SnapshotStore,
    materialize,
    utc_cutoff,
    validate,
)


class FakeProvider:
    def load_as_of(self, cutoff):
        return Inputs(cutoff.isoformat(), cutoff.isoformat(), "sha256:fixture", "reconstructed", {})


class FakeModel:
    version = "test-v1"
    def infer(self, inputs):
        return dict(zip(ASSETS, (0.4, 0.3, 0.3)))


def test_materialization_is_idempotent_and_current(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    now = datetime(2026, 6, 18, tzinfo=timezone.utc)
    one = materialize(FakeProvider(), FakeModel(), store, now)
    two = materialize(FakeProvider(), FakeModel(), store, now)
    assert one == two
    assert store.current(now)["visibility_status"] == "available"
    assert store.current(datetime(2026, 7, 1, tzinfo=timezone.utc))["visibility_status"] == "stale"


@pytest.mark.parametrize("weights", [
    {"BTC": 1, "ETH": 0, "USD": float("nan")},
    {"BTC": -0.1, "ETH": 0.5, "USD": 0.6},
    {"BTC": 0.2, "ETH": 0.2, "USD": 0.2},
    {"ETH": 0.4, "BTC": 0.3, "USD": 0.3},
])
def test_rejects_invalid_weights(tmp_path, weights):
    cutoff = utc_cutoff(datetime(2026, 6, 18, tzinfo=timezone.utc))
    snapshot = {"model": "ppo_macro_wf_early", "variant": "early_yearly_walkforward_macro",
                "decision_date": cutoff.date().isoformat(), "weights": weights,
                "model_version": "v", "input_fingerprint": "f", "costs": {}}
    snapshot.update(input_available_at=cutoff.isoformat(), input_captured_at=cutoff.isoformat())
    with pytest.raises(ValueError):
        validate(snapshot, cutoff)


def test_failed_inputs_preserve_last_valid(tmp_path, monkeypatch):
    monkeypatch.setenv("PANICRADAR_PRIVATE_RUN", "1")
    store = SnapshotStore(tmp_path / "state.sqlite")
    now = datetime(2026, 6, 18, tzinfo=timezone.utc)
    expected = materialize(FakeProvider(), FakeModel(), store, now)
    class Late:
        def load_as_of(self, cutoff):
            return Inputs("2026-06-16T00:00:00+00:00", "2026-06-17T00:00:00+00:00", "late", "unknown", {})
    with pytest.raises(Exception):
        materialize(Late(), FakeModel(), store, now)
    assert store.current(now)["run_id"] == expected["run_id"]
