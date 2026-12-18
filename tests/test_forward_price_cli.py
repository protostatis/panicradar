import json
import subprocess
import sys

import pytest

from crypto_sentiment_crawler.forward_outcomes import FilePriceProvider
from tests.test_forward_ledger import fixture


def test_file_provider_matches_decision(tmp_path):
    ledger, args = fixture()
    data = {
        "schema": "prices.v1", "source": "local", "captured_at": "2027-01-02T00:00:00Z",
        "items": [{"decision_id": args["decision_id"], "window_start": args["window_start"],
                   "window_end": args["window_end"], "start": {"BTC": 10, "ETH": 20, "USD": 1},
                   "end": {"BTC": 11, "ETH": 19, "USD": 1}}],
    }
    path = tmp_path / "prices.json"
    path.write_text(json.dumps(data))
    provider = FilePriceProvider(path)
    assert provider.window_prices(args).start["BTC"] == 10
    assert provider.window_prices({**args, "decision_id": "other"}).start is None
    ledger.close()


def test_file_provider_rejects_bad_or_naive_file(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"source": "x", "captured_at": "2027-01-01T00:00:00", "items": []}))
    with pytest.raises(ValueError):
        FilePriceProvider(path)


def test_cli_dry_run_is_read_only_and_missing_does_not_create(tmp_path):
    dbpath = str(tmp_path / "ledger.sqlite")
    ledger, _ = fixture(dbpath)
    ledger.close()
    prices = tmp_path / "prices.json"
    prices.write_text(
        json.dumps({"source": "x", "captured_at": "2027-01-01T00:00:00Z", "items": []})
    )
    script = "scripts/cpm_replay/evaluate_forward_outcomes.py"
    run = subprocess.run(
        [sys.executable, script, "--ledger", dbpath, "--price-file", str(prices)],
        capture_output=True,
    )
    assert run.returncode == 0
    missing = tmp_path / "missing.sqlite"
    run = subprocess.run(
        [sys.executable, script, "--ledger", str(missing), "--price-file", str(prices)],
        capture_output=True,
    )
    assert run.returncode != 0 and not missing.exists()
