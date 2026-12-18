from datetime import datetime, timezone
from types import MappingProxyType

import pytest

from crypto_sentiment_crawler.forward_outcomes import WindowPrices, evaluate_due_decisions
from tests.test_forward_ledger import fixture


class Provider:
    def __init__(self, prices):
        self.prices = prices

    def window_prices(self, decision):
        if isinstance(self.prices, Exception):
            raise self.prices
        return self.prices


def setup(tmp_path):
    ledger, args = fixture(str(tmp_path / "ledger.sqlite"))
    ledger.publish(**args)
    return ledger


def test_open_skipped_and_realized_and_retry(tmp_path):
    ledger = setup(tmp_path)
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    prices = WindowPrices({"BTC": 100, "ETH": 200, "USD": 1}, {"BTC": 110, "ETH": 180, "USD": 1})
    assert evaluate_due_decisions(ledger, Provider(prices), now)["open"] == 1
    now = datetime(2027, 1, 2, tzinfo=timezone.utc)
    result = evaluate_due_decisions(ledger, Provider(prices), now)
    assert result["results"][0]["result"] == "realized"
    outcome = ledger.get("decision-1")["current_outcome"]
    assert outcome["turnover_l1"] == pytest.approx(0.2)
    assert outcome["portfolio_net"] == pytest.approx(outcome["portfolio_gross"] - 0.0002)
    assert outcome["benchmark_return"] == pytest.approx(0.03)
    assert evaluate_due_decisions(ledger, Provider(prices), now)["already_realized"] == 1
    assert len(ledger.get("decision-1")["outcomes"]) == 1


def test_unavailable_idempotent_then_recovery_correction(tmp_path):
    ledger = setup(tmp_path)
    now = datetime(2027, 1, 2, tzinfo=timezone.utc)
    missing = WindowPrices(None, None)
    missing_result = evaluate_due_decisions(ledger, Provider(missing), now)
    assert missing_result["results"][0]["result"] == "unavailable"
    assert evaluate_due_decisions(ledger, Provider(missing), now)["idempotent"] == 1
    prices = WindowPrices({"BTC": 100, "ETH": 200, "USD": 1}, {"BTC": 110, "ETH": 180, "USD": 1})
    evaluate_due_decisions(ledger, Provider(prices), now)
    events = ledger.get("decision-1")["outcomes"]
    assert [event["status"] for event in events] == ["unavailable", "realized"]
    assert len({event["event_id"] for event in events}) == 2


def test_provider_exception_and_invalid_prices_are_unavailable(tmp_path):
    ledger = setup(tmp_path)
    now = datetime(2027, 1, 2, tzinfo=timezone.utc)
    evaluate_due_decisions(ledger, Provider(RuntimeError("offline")), now)
    assert ledger.get("decision-1")["status"] == "unavailable"
    other = tmp_path / "other"
    other.mkdir()
    ledger2 = setup(other)
    bad = WindowPrices({"BTC": 0, "ETH": 1, "USD": 1}, {"BTC": 1, "ETH": 1, "USD": 1})
    evaluate_due_decisions(ledger2, Provider(bad), now)
    assert ledger2.get("decision-1")["status"] == "unavailable"


def test_changed_unavailable_reason_appends_correction_event(tmp_path):
    ledger = setup(tmp_path)
    now = datetime(2027, 1, 2, tzinfo=timezone.utc)
    first = evaluate_due_decisions(ledger, Provider(RuntimeError("offline")), now)
    assert first["results"][0]["result"] == "unavailable"
    second = evaluate_due_decisions(ledger, Provider(WindowPrices(None, None)), now)
    assert second["results"][0]["result"] == "unavailable"
    events = ledger.get("decision-1")["outcomes"]
    assert [event["status"] for event in events] == ["unavailable", "unavailable"]
    assert len({event["event_id"] for event in events}) == 2


def test_mapping_proxy_prices_are_canonicalized(tmp_path):
    ledger = setup(tmp_path)
    now = datetime(2027, 1, 2, tzinfo=timezone.utc)
    prices = WindowPrices(
        MappingProxyType({"BTC": 100, "ETH": 200, "USD": 1}),
        MappingProxyType({"BTC": 110, "ETH": 180, "USD": 1}),
    )
    result = evaluate_due_decisions(ledger, Provider(prices), now)
    assert result["results"][0]["result"] == "realized"
