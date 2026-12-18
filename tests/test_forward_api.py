from fastapi import FastAPI
from fastapi.testclient import TestClient

from crypto_sentiment_crawler.dashboard.routes import router
from crypto_sentiment_crawler.forward_ledger import ForwardLedger


def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_unconfigured_and_missing_are_unavailable_without_creation(tmp_path, monkeypatch):
    monkeypatch.delenv("PANICRADAR_FORWARD_LEDGER_PATH", raising=False)
    target = tmp_path / "missing.sqlite"
    result = client().get("/api/portfolio/forward").json()
    assert result["status"] == "unavailable"
    assert not target.exists()
    monkeypatch.setenv("PANICRADAR_FORWARD_LEDGER_PATH", str(target))
    assert client().get("/api/portfolio/forward").json()["status"] == "unavailable"
    assert not target.exists()


def test_empty_ledger_is_not_zero_performance(tmp_path, monkeypatch):
    path = tmp_path / "empty.sqlite"
    ledger = ForwardLedger(path)
    ledger.close()
    monkeypatch.setenv("PANICRADAR_FORWARD_LEDGER_PATH", str(path))
    result = client().get("/api/portfolio/forward").json()
    assert result["status"] == "empty"
    assert result["summary"]["decisions"] == 0
    assert "no records" in result["disclaimer"].lower()


def test_populated_and_read_only(tmp_path, monkeypatch):
    path = tmp_path / "ledger.sqlite"
    ledger = ForwardLedger(path)
    ledger.publish(
        decision_id="d1",
        published_at="2025-01-01T00:00:00Z",
        model_version="m1",
        run_id="r1",
        weights={"BTC": 1, "ETH": 0, "USD": 0},
        benchmark={"BTC": 0, "ETH": 0, "USD": 1},
        cost_bps=1,
        cost_rule="l1",
        input_cutoff="2024-12-31T00:00:00Z",
        input_identity="hash",
        window_start="2025-01-02T00:00:00Z",
        window_end="2025-01-03T00:00:00Z",
    )
    ledger.append_outcome(
        event_id="e1",
        decision_id="d1",
        recorded_at="2025-01-04T00:00:00Z",
        prices_start={"BTC": 1, "ETH": 1, "USD": 1},
        prices_end={"BTC": 2, "ETH": 1, "USD": 1},
    )
    ledger.append_outcome(
        event_id="e2",
        decision_id="d1",
        recorded_at="2025-01-05T00:00:00Z",
        prices_start=None,
        prices_end=None,
        reason="correction",
        correction=True,
    )
    ledger.close()
    before = path.read_bytes()
    monkeypatch.setenv("PANICRADAR_FORWARD_LEDGER_PATH", str(path))
    result = client().get("/api/portfolio/forward").json()
    assert result["decisions"][0]["status"] == "unavailable"
    assert [e["event_id"] for e in result["decisions"][0]["outcomes"]] == ["e1", "e2"]
    assert result["summary"]["unavailable"] == 1
    assert path.read_bytes() == before


def test_corrupt_database_is_safe(tmp_path, monkeypatch):
    path = tmp_path / "bad.sqlite"
    path.write_text("not sqlite")
    monkeypatch.setenv("PANICRADAR_FORWARD_LEDGER_PATH", str(path))
    result = client().get("/api/portfolio/forward").json()
    assert result["status"] == "unavailable"
    assert str(path) not in str(result)
