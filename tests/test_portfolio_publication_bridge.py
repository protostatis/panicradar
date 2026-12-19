import pytest

from crypto_sentiment_crawler.forward_ledger import ForwardLedger, LedgerError
from crypto_sentiment_crawler.portfolio_publication import publish_validated_snapshot


def snap():
    return {
        "status": "valid", "model": "ppo_macro_wf_early",
        "variant": "early_yearly_walkforward_macro", "run_id": "run-1",
        "model_version": "v1", "decision_date": "2026-12-14",
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "input_fingerprint": "sha256:input", "input_available_at": "2026-12-14T00:00:00Z",
        "input_captured_at": "2026-12-14T00:00:00Z",
        "costs": {"cost_bps": 8, "cost_rule": "fee-v1"},
    }


def publish(ledger, snapshot=None, **overrides):
    args = dict(published_at="2026-12-15T00:00:00Z", window_start="2026-12-15T01:00:00Z",
                window_end="2026-12-22T00:00:00Z", input_cutoff="2026-12-14T00:00:00Z",
                benchmark={"BTC": 0.5, "ETH": 0.5, "USD": 0},
                previous_weights={"BTC": 0, "ETH": 0, "USD": 1})
    args.update(overrides)
    return publish_validated_snapshot(ledger, snapshot or snap(), **args)


def test_publish_is_idempotent_and_keeps_immutable_input(tmp_path):
    ledger = ForwardLedger(tmp_path / "ledger.sqlite")
    try:
        assert publish(ledger)
        assert publish(ledger) is False
        rows = ledger.list_decisions()
        assert len(rows) == 1
        assert rows[0]["weights"] == snap()["weights"]
        assert rows[0]["benchmark"] == {"BTC": 0.5, "ETH": 0.5, "USD": 0.0}
    finally:
        ledger.close()


@pytest.mark.parametrize("change", [
    {"status": "failed"}, {"model": "other"}, {"variant": "other"},
    {"weights": {"BTC": 2, "ETH": 0, "USD": 0}},
    {"input_captured_at": "2026-12-15T00:00:00Z"},
    {"decision_date": "2026-12-13"}, {"costs": None},
])
def test_invalid_snapshots_fail_closed(tmp_path, change):
    ledger = ForwardLedger(tmp_path / "ledger.sqlite")
    try:
        with pytest.raises(LedgerError):
            publish(ledger, {**snap(), **change})
        assert ledger.list_decisions() == []
    finally:
        ledger.close()


def test_cost_mismatch_and_ledger_window_rules(tmp_path):
    ledger = ForwardLedger(tmp_path / "ledger.sqlite")
    try:
        with pytest.raises(LedgerError):
            publish(ledger, cost_rule="other")
        with pytest.raises(LedgerError):
            publish(ledger, published_at="2026-12-16T00:00:00Z")
        with pytest.raises(LedgerError):
            publish(ledger, input_cutoff="2026-12-16T00:00:00Z")
        assert ledger.list_decisions() == []
    finally:
        ledger.close()


def test_default_id_stable_and_conflicts_on_changed_publication(tmp_path):
    ledger = ForwardLedger(tmp_path / "ledger.sqlite")
    try:
        assert publish(ledger)
        assert publish(ledger) is False
        changed = snap()
        changed["weights"] = {"BTC": 0.4, "ETH": 0.4, "USD": 0.2}
        with pytest.raises(LedgerError):
            publish(ledger, changed)
    finally:
        ledger.close()


def test_weight_tolerance_matches_ledger(tmp_path):
    ledger = ForwardLedger(tmp_path / "ledger.sqlite")
    try:
        snapshot = snap()
        snapshot["weights"] = {"BTC": 0.4, "ETH": 0.3, "USD": 0.3000005}
        with pytest.raises(LedgerError):
            publish(ledger, snapshot)
        snapshot["weights"] = {"BTC": 0.4, "ETH": 0.3, "USD": 0.3}
        assert publish(ledger, snapshot)
    finally:
        ledger.close()
