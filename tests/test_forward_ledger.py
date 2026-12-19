from concurrent.futures import ThreadPoolExecutor

import pytest

from crypto_sentiment_crawler.forward_ledger import ForwardLedger, LedgerError


def fixture(path=":memory:"):
    ledger = ForwardLedger(path)
    args = dict(
        decision_id="decision-1",
        published_at="2026-12-24T00:00:00Z",
        model_version="model@abc",
        run_id="run-1",
        weights={"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        benchmark={"BTC": 0.6, "ETH": 0.3, "USD": 0.1},
        cost_bps=10,
        cost_rule="10bps-per-unit-L1",
        input_cutoff="2026-12-23T23:00:00Z",
        input_identity="sha256:input",
        window_start="2026-12-25T00:00:00Z",
        window_end="2027-01-01T00:00:00Z",
        previous_weights={"BTC": 0.4, "ETH": 0.3, "USD": 0.3},
    )
    return ledger, args


def test_idempotent_and_immutable_and_pending():
    db, args = fixture()
    assert db.publish(**args)
    assert not db.publish(**args)
    assert db.get("decision-1")["status"] == "pending"
    with pytest.raises(LedgerError):
        db.publish(**{**args, "weights": {"BTC": 0.2, "ETH": 0.3, "USD": 0.5}})


def test_outcome_and_correction_are_events():
    db, args = fixture()
    db.publish(**args)
    start = {"BTC": 100, "ETH": 200, "USD": 1}
    end = {"BTC": 110, "ETH": 180, "USD": 1}
    assert db.append_outcome(
        event_id="missing",
        decision_id="decision-1",
        recorded_at="2027-01-01T00:00:00Z",
        prices_start=None,
        prices_end=None,
        reason="provider gap",
    )
    assert db.get("decision-1")["status"] == "unavailable"
    with pytest.raises(LedgerError):
        db.append_outcome(
            event_id="early",
            decision_id="decision-1",
            recorded_at="2026-12-31T23:59:00Z",
            prices_start=start,
            prices_end=end,
        )
    assert db.append_outcome(
        event_id="corrected",
        decision_id="decision-1",
        recorded_at="2027-01-02T00:00:00Z",
        prices_start=start,
        prices_end=end,
        correction=True,
        reason="prices recovered",
    )
    outcome = db.get("decision-1")["current_outcome"]
    assert outcome["portfolio_gross"] == pytest.approx(0.5 * 0.1 + 0.3 * -0.1)
    assert outcome["turnover_l1"] == pytest.approx(0.2)
    assert outcome["cost_return"] == pytest.approx(0.0002)
    assert outcome["portfolio_net"] == pytest.approx(0.0198)
    assert outcome["benchmark_return"] == pytest.approx(0.03)
    assert len(db.get("decision-1")["outcomes"]) == 2


def test_sql_cannot_update_or_delete_ledger_rows(tmp_path):
    path = str(tmp_path / "ledger.sqlite")
    db, args = fixture(path)
    db.publish(**args)
    db.append_outcome(
        event_id="first",
        decision_id="decision-1",
        recorded_at="2027-01-01T00:00:00Z",
        prices_start=None,
        prices_end=None,
    )
    decision_before = tuple(db.db.execute("SELECT * FROM published_decisions").fetchone())
    event_before = tuple(db.db.execute("SELECT * FROM outcome_events").fetchone())

    for sql in (
        "UPDATE published_decisions SET model_version='rewritten'",
        "DELETE FROM published_decisions",
        "UPDATE outcome_events SET reason='rewritten'",
        "DELETE FROM outcome_events",
    ):
        with pytest.raises(Exception, match="immutable|deleted|append-only"):
            db.db.execute(sql)

    assert tuple(db.db.execute("SELECT * FROM published_decisions").fetchone()) == decision_before
    assert tuple(db.db.execute("SELECT * FROM outcome_events").fetchone()) == event_before
    db.close()


def test_open_existing_database_installs_immutability_triggers(tmp_path):
    path = str(tmp_path / "legacy.sqlite")
    import sqlite3

    legacy = sqlite3.connect(path)
    legacy.executescript("""
        CREATE TABLE published_decisions (
          decision_id TEXT PRIMARY KEY, published_at TEXT NOT NULL, model_version TEXT NOT NULL,
          run_id TEXT NOT NULL, weights_json TEXT NOT NULL, benchmark_json TEXT NOT NULL,
          cost_bps REAL NOT NULL, cost_rule TEXT NOT NULL, input_cutoff TEXT NOT NULL,
          input_identity TEXT NOT NULL, window_start TEXT NOT NULL, window_end TEXT NOT NULL,
          previous_weights_json TEXT NOT NULL, decision_json TEXT NOT NULL
        );
        CREATE TABLE outcome_events (
          event_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL REFERENCES published_decisions,
          recorded_at TEXT NOT NULL, status TEXT NOT NULL, payload_json TEXT NOT NULL,
          reason TEXT NOT NULL
        );
    """)
    legacy.close()

    db, args = fixture(path)
    assert db.publish(**args)
    with pytest.raises(Exception, match="immutable"):
        db.db.execute("UPDATE published_decisions SET model_version='rewritten'")
    db.close()


@pytest.mark.parametrize(
    "change",
    [
        {"weights": {"BTC": -1, "ETH": 1, "USD": 1}},
        {"weights": {"BTC": float("nan"), "ETH": 0, "USD": 0}},
        {"published_at": "2026-12-26T00:00:00Z"},
        {"model_version": ""},
    ],
)
def test_rejects_invalid_publication(change):
    db, args = fixture()
    with pytest.raises(LedgerError):
        db.publish(**{**args, **change})


def test_concurrent_same_publish(tmp_path):
    path = str(tmp_path / "ledger.sqlite")
    _, args = fixture(path)
    ForwardLedger(path).close()

    def insert(_):
        db = ForwardLedger(path)
        try:
            return db.publish(**args)
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(insert, range(6)))
    assert sum(results) == 1


def test_list_decisions_and_rejects_bad_prices_and_dates():
    db, args = fixture()
    z = {
        **args,
        "decision_id": "decision-2",
        "run_id": "run-2",
        "window_start": "2027-01-01T00:00:00Z",
        "window_end": "2027-01-08T00:00:00Z",
    }
    db.publish(**args)
    db.publish(**z)
    assert [row["decision_id"] for row in db.list_decisions()] == ["decision-1", "decision-2"]
    with pytest.raises(LedgerError):
        db.append_outcome(
            event_id="bad-prices",
            decision_id="decision-1",
            recorded_at="2027-01-01T00:00:00Z",
            prices_start={"BTC": "bad", "ETH": 1, "USD": 1},
            prices_end={"BTC": 2, "ETH": 1, "USD": 1},
        )
    with pytest.raises(LedgerError):
        db.append_outcome(
            event_id="naive-time",
            decision_id="decision-1",
            recorded_at="2027-01-01T00:00:00",
            prices_start=None,
            prices_end=None,
        )
    with pytest.raises(LedgerError):
        db.append_outcome(
            event_id="unknown",
            decision_id="missing",
            recorded_at="2027-01-01T00:00:00Z",
            prices_start=None,
            prices_end=None,
        )


def test_identical_outcome_retry_is_idempotent_and_event_id_conflicts_are_rejected():
    db, args = fixture()
    db.publish(**args)
    prices_start = {"BTC": 100, "ETH": 100, "USD": 1}
    prices_end = {"BTC": 110, "ETH": 90, "USD": 1}
    first = db.append_outcome(
        event_id="retryable",
        decision_id="decision-1",
        recorded_at="2027-01-02T00:00:00Z",
        prices_start=prices_start,
        prices_end=prices_end,
    )
    assert first is True
    assert db.append_outcome(
        event_id="retryable",
        decision_id="decision-1",
        recorded_at="2027-01-02T00:00:00Z",
        prices_start=prices_start,
        prices_end=prices_end,
    ) is False

    second = {
        **args,
        "decision_id": "decision-2",
        "run_id": "run-2",
        "window_start": "2027-01-01T00:00:00Z",
        "window_end": "2027-01-08T00:00:00Z",
    }
    db.publish(**second)
    with pytest.raises(LedgerError):
        db.append_outcome(
            event_id="retryable",
            decision_id="decision-2",
            recorded_at="2027-01-02T00:00:00Z",
            prices_start=prices_start,
            prices_end=prices_end,
        )


def test_concurrent_identical_outcome_retries_are_idempotent(tmp_path):
    path = str(tmp_path / "ledger.sqlite")
    db = ForwardLedger(path)
    _, args = fixture(path)
    db.publish(**args)
    db.close()
    prices_start = {"BTC": 100, "ETH": 100, "USD": 1}
    prices_end = {"BTC": 110, "ETH": 95, "USD": 1}

    def attempt(_):
        local = ForwardLedger(path)
        try:
            return local.append_outcome(
                event_id="same-event",
                decision_id="decision-1",
                recorded_at="2027-01-02T00:00:00Z",
                prices_start=prices_start,
                prices_end=prices_end,
            )
        finally:
            local.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(attempt, range(4)))
    assert sum(results) == 1
    check = ForwardLedger(path)
    assert len(check.get("decision-1")["outcomes"]) == 1


def test_concurrent_competing_initial_outcomes_only_one_wins(tmp_path):
    path = str(tmp_path / "ledger.sqlite")
    db = ForwardLedger(path)
    _, args = fixture(path)
    db.publish(**args)
    db.close()

    def attempt(index):
        local = ForwardLedger(path)
        try:
            return local.append_outcome(
                event_id=f"competing-{index}",
                decision_id="decision-1",
                recorded_at="2027-01-02T00:00:00Z",
                prices_start=None,
                prices_end=None,
                reason=f"attempt {index}",
            )
        except LedgerError:
            return False
        finally:
            local.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(attempt, range(4)))
    assert sum(results) == 1
    check = ForwardLedger(path)
    assert len(check.get("decision-1")["outcomes"]) == 1


def test_rejects_overlapping_windows_across_decisions():
    db, args = fixture()
    db.publish(**args)
    overlap = {
        **args,
        "decision_id": "decision-overlap",
        "run_id": "run-overlap",
        "window_start": "2026-12-31T00:00:00Z",
        "window_end": "2027-01-02T00:00:00Z",
    }
    with pytest.raises(LedgerError, match="overlaps"):
        db.publish(**overlap)
    adjacent = {
        **args,
        "decision_id": "decision-adjacent",
        "run_id": "run-adjacent",
        "published_at": "2026-12-26T00:00:00Z",
        "window_start": "2027-01-01T00:00:00Z",
        "window_end": "2027-01-08T00:00:00Z",
    }
    assert db.publish(**adjacent)
