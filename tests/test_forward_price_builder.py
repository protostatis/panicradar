from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from crypto_sentiment_crawler.forward_ledger import ForwardLedger
from crypto_sentiment_crawler.forward_outcomes import FilePriceProvider, evaluate_due_decisions
from scripts.cpm_replay.build_forward_prices import (
    build_price_document,
    candle_date_for_window,
    lookup_close_prices,
)

ROOT = Path(__file__).resolve().parents[1]


def _market_frame(rows: list[tuple[str, str, float]]) -> pd.DataFrame:
    df = pd.DataFrame(
        [
            {"time": pd.Timestamp(day), "ticker": ticker, "close": close}
            for day, ticker, close in rows
        ]
    ).set_index("time")
    return df


def _decision(
    decision_id: str = "m2-dec-1",
    window_start: str = "2027-01-01T00:10:00+00:00",
    window_end: str = "2027-01-08T00:10:00+00:00",
    *,
    input_cutoff: str = "2026-12-25T00:10:00+00:00",
    published_at: str = "2026-12-28T15:00:00+00:00",
) -> dict:
    return {
        "decision_id": decision_id,
        "published_at": published_at,
        "model_version": "owner-approved-2026-fold-v1",
        "run_id": f"run-{decision_id}",
        "weights": {"BTC": 0.5, "ETH": 0.3, "USD": 0.2},
        "benchmark": {"BTC": 0.6, "ETH": 0.3, "USD": 0.1},
        "cost_bps": 10.0,
        "cost_rule": "10bps-per-unit-L1",
        "input_cutoff": input_cutoff,
        "input_identity": "sha256:abc",
        "window_start": window_start,
        "window_end": window_end,
        "previous_weights": {"BTC": 0.0, "ETH": 0.0, "USD": 1.0},
    }


def test_candle_date_maps_friday_cutoff_to_thursday_close():
    start = candle_date_for_window(datetime(2027, 1, 1, 0, 10, tzinfo=timezone.utc))
    end = candle_date_for_window(datetime(2027, 1, 8, 0, 10, tzinfo=timezone.utc))
    assert str(start) == "2026-12-31"
    assert str(end) == "2027-01-07"


def test_build_price_document_skips_open_and_missing_and_realizes_closed(tmp_path):
    ledger_path = tmp_path / "forward.sqlite"
    ledger = ForwardLedger(ledger_path)
    dec_closed = _decision(
        "dec-closed",
        "2027-01-01T00:10:00+00:00",
        "2027-01-08T00:10:00+00:00",
        input_cutoff="2026-12-25T00:10:00+00:00",
        published_at="2026-12-25T00:15:00+00:00",
    )
    dec_missing = _decision(
        "dec-missing",
        "2026-12-18T00:10:00+00:00",
        "2026-12-25T00:10:00+00:00",
        input_cutoff="2026-12-11T00:10:00+00:00",
        published_at="2026-12-11T00:15:00+00:00",
    )
    dec_open = _decision(
        "dec-open",
        "2027-01-08T00:10:00+00:00",
        "2027-01-15T00:10:00+00:00",
        input_cutoff="2027-01-01T00:10:00+00:00",
        published_at="2027-01-01T00:15:00+00:00",
    )
    for dec in (dec_closed, dec_missing, dec_open):
        ledger.publish(**dec)

    market = _market_frame(
        [
            ("2026-12-31", "BTC-USD", 100_000.0),
            ("2026-12-31", "ETH-USD", 3_000.0),
            ("2027-01-07", "BTC-USD", 110_000.0),
            ("2027-01-07", "ETH-USD", 2_700.0),
            # Only BTC on 2026-12-17 / 2026-12-24 -> ETH missing, must not forward-fill
            ("2026-12-17", "BTC-USD", 90_000.0),
            ("2026-12-24", "BTC-USD", 95_000.0),
        ]
    )
    now = datetime(2027, 1, 8, 0, 30, tzinfo=timezone.utc)
    doc, missing = build_price_document(
        decisions=[dec_closed, dec_missing, dec_open],
        market=market,
        now=now,
    )
    assert doc["schema"] == "panicradar.forward_prices.v1"
    assert missing == 1
    assert [item["decision_id"] for item in doc["items"]] == ["dec-closed"]
    assert list(doc["items"][0]["start"].keys()) == ["BTC", "ETH", "USD"]
    assert doc["items"][0]["start"] == {"BTC": 100_000.0, "ETH": 3_000.0, "USD": 1.0}
    assert doc["items"][0]["end"] == {"BTC": 110_000.0, "ETH": 2_700.0, "USD": 1.0}

    price_file = tmp_path / "prices.json"
    price_file.write_text(json.dumps(doc), encoding="utf-8")
    provider = FilePriceProvider(price_file)
    summary = evaluate_due_decisions(ledger, provider, now)
    assert summary["evaluated"] == 2
    assert summary["open"] == 1
    assert ledger.get("dec-closed")["status"] == "realized"
    assert ledger.get("dec-missing")["status"] == "unavailable"
    assert ledger.get("dec-open")["status"] == "pending"
    ledger.close()


def test_lookup_rejects_nonpositive_or_missing_assets():
    market = _market_frame(
        [
            ("2026-12-31", "BTC-USD", 0.0),
            ("2026-12-31", "ETH-USD", 3_000.0),
        ]
    )
    assert lookup_close_prices(market, datetime(2026, 12, 31, tzinfo=timezone.utc).date()) is None


def test_cli_no_fetch_writes_valid_price_file_and_keeps_ledger_read_only(tmp_path):
    ledger_path = tmp_path / "forward.sqlite"
    ledger = ForwardLedger(ledger_path)
    ledger.publish(**_decision())
    ledger.close()
    before = ledger_path.read_bytes()

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    market = _market_frame(
        [
            ("2026-12-31", "BTC-USD", 95_000.0),
            ("2026-12-31", "ETH-USD", 3_100.0),
            ("2027-01-07", "BTC-USD", 104_500.0),
            ("2027-01-07", "ETH-USD", 3_410.0),
        ]
    )
    market.to_parquet(data_dir / "ticker_daily_extended.pqt")

    out_path = tmp_path / "prices" / "current.json"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/cpm_replay/build_forward_prices.py"),
            "--ledger",
            str(ledger_path),
            "--data-dir",
            str(data_dir),
            "--out",
            str(out_path),
            "--now",
            "2027-01-08T00:30:00Z",
            "--no-fetch",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "written"
    assert payload["due_decisions"] == 1
    assert payload["priced_items"] == 1
    assert payload["missing_items"] == 0
    assert ledger_path.read_bytes() == before
    provider = FilePriceProvider(out_path)
    assert provider.window_prices(_decision()).end["BTC"] == 104_500.0
