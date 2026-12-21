#!/usr/bin/env python3
"""Build a captured weekly PPO input snapshot from market data.

This is the owner-approved research data producer for the private paper
pipeline. It fetches Coinbase daily candles and reconstructed macro proxies,
extends the local research history, computes the latest completed weekly frame
features, and writes a ``panicradar.weekly_inputs.v1`` JSON file. The audit
status defaults to ``owner-approved-reconstructed``; it never claims PIT audit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time as _time
import urllib.request
from datetime import datetime, timedelta, timezone
from datetime import time as clock_time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "ppo_macro"))

import ppo_lib as ppo_lib  # noqa: E402
from weekly_inference import (  # noqa: E402
    CUTOFF_TIME,
    CUTOFF_WEEKDAY,
    _canonical,
    _parse_utc,
    utc_cutoff,
)

INPUT_SCHEMA = "panicradar.weekly_inputs.v1"
DEFAULT_AUDIT_STATUS = "owner-approved-reconstructed"
ASSETS = ("BTC", "ETH", "USD")
MACRO_TICKERS = {"^VIX": "vix", "DX-Y.NYB": "dxy", "^TNX": "tnx", "^GSPC": "spx"}
OHLC = ("open", "high", "low", "close")


def _atomic_parquet(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    frame.to_parquet(temp)
    os.replace(temp, path)


def _fetch_coinbase(product: str, start: datetime, end: datetime) -> pd.DataFrame:
    out: dict[datetime, list] = {}
    cursor = start
    while cursor < end:
        page_end = min(cursor + timedelta(days=290), end)
        url = (
            f"https://api.exchange.coinbase.com/products/{product}/candles"
            f"?granularity=86400&start={cursor:%Y-%m-%dT%H:%M:%SZ}"
            f"&end={page_end:%Y-%m-%dT%H:%M:%SZ}"
        )
        request = urllib.request.Request(url, headers={"User-Agent": "panicradar-weekly/1.0"})
        rows = None
        for attempt in range(4):
            try:
                rows = json.load(urllib.request.urlopen(request, timeout=30))
                break
            except Exception:
                if attempt == 3:
                    raise
                _time.sleep(2)
        for row in rows or []:
            stamp = datetime.fromtimestamp(row[0], timezone.utc).replace(tzinfo=None)
            out[stamp] = row
        cursor = page_end
        _time.sleep(0.1)
    if not out:
        raise ValueError(f"no Coinbase candles returned for {product}")
    index = sorted(out)
    return pd.DataFrame(
        [
            [out[d][1], out[d][2], out[d][3], out[d][4], out[d][5], product]
            for d in index
        ],
        columns=["low", "high", "open", "close", "volume", "ticker"],
        index=pd.DatetimeIndex(index, name="time"),
    )


def update_market_data(data_dir: Path, now: datetime, no_fetch: bool) -> pd.DataFrame:
    extended = data_dir / "ticker_daily_extended.pqt"
    base = data_dir / "ticker_daily_base.pqt"
    if no_fetch:
        if not extended.is_file():
            raise ValueError("extended market data is unavailable with --no-fetch")
        return pd.read_parquet(extended)
    if not base.is_file():
        raise ValueError("base market data is required to fetch fresh candles")
    old = pd.read_parquet(base)
    last_complete = (now.astimezone(timezone.utc) - timedelta(days=1)).date()
    start = datetime(2022, 7, 1, tzinfo=timezone.utc).replace(tzinfo=None)
    end = datetime.combine(last_complete + timedelta(days=1), clock_time.min)
    parts = [
        _fetch_coinbase(product, start, end) for product in ("BTC-USD", "ETH-USD")
    ]
    fetched = pd.concat(parts).sort_index()
    fetched = fetched[fetched.index.date <= last_complete]
    ext_old = old[old.index <= pd.Timestamp("2022-07-30")].copy()
    ext_new = fetched[fetched.index >= pd.Timestamp("2022-07-31")].copy()
    if ext_old.empty or ext_new.empty:
        raise ValueError("fresh market data did not extend the base history")
    extended_frame = pd.concat([ext_old, ext_new]).sort_index()
    extended_frame.index.name = "time"
    if extended_frame[list(OHLC)].isna().any().any():
        raise ValueError("fresh market data contains missing OHLC values")
    _atomic_parquet(extended_frame, extended)
    return extended_frame


def update_macro_data(data_dir: Path, now: datetime, no_fetch: bool) -> pd.DataFrame:
    path = data_dir / "macro_daily.pqt"
    if no_fetch:
        if not path.is_file():
            raise ValueError("macro data is unavailable with --no-fetch")
        return pd.read_parquet(path)
    import yfinance as yf

    last_complete = (now.astimezone(timezone.utc) - timedelta(days=1)).date()
    end = (last_complete + timedelta(days=1)).strftime("%Y-%m-%d")
    series = {}
    for ticker, name in MACRO_TICKERS.items():
        frame = yf.download(
            ticker,
            start="2016-04-01",
            end=end,
            progress=False,
            auto_adjust=True,
            group_by="column",
        )
        if frame is None or frame.empty:
            raise ValueError(f"macro download returned no data for {ticker}")
        if isinstance(frame.columns, pd.MultiIndex):
            close = (
                frame["Close"][ticker]
                if ticker in frame["Close"].columns
                else frame["Close"].iloc[:, 0]
            )
        else:
            close = frame["Close"]
        series[name] = close.dropna()
    macro = pd.DataFrame(series).sort_index()
    macro.index = pd.to_datetime(macro.index).tz_localize(None)
    macro = macro.ffill()
    if macro.empty or macro.isna().any().any():
        raise ValueError("macro data contains missing values")
    _atomic_parquet(macro, path)
    return macro


def _default_prev_weights(m2_store: Path | None) -> list[float]:
    if m2_store is not None and m2_store.is_file():
        import sqlite3

        uri = m2_store.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            row = conn.execute(
                "SELECT body FROM current_snapshot JOIN snapshots USING(run_id) "
                "WHERE singleton=1"
            ).fetchone()
        finally:
            conn.close()
        if row:
            weights = json.loads(row[0]).get("weights", {})
            values = [float(weights.get(asset, 0.0)) for asset in ASSETS]
            if abs(sum(values) - 1.0) <= 1e-8 and all(x >= 0 for x in values):
                return values
    return [0.6, 0.3, 0.1]


def next_cutoff(now: datetime, schedule: str) -> datetime:
    now = now.astimezone(timezone.utc)
    if schedule == "current":
        return utc_cutoff(now)
    days = (CUTOFF_WEEKDAY - now.weekday()) % 7
    cutoff = datetime.combine(
        now.date() + timedelta(days=days), CUTOFF_TIME, timezone.utc
    )
    if cutoff <= now:
        cutoff += timedelta(days=7)
    return cutoff


def build_input_document(
    *,
    features: list[float],
    prev_weights: list[float],
    cutoff: datetime,
    available_at: datetime,
    captured_at: datetime,
    audit_status: str,
    frame_date: str,
) -> dict:
    if len(features) != 38 or not all(isinstance(x, (int, float)) for x in features):
        raise ValueError("features must contain 38 finite numbers")
    if len(prev_weights) != 3 or any(x < 0 for x in prev_weights):
        raise ValueError("prev_weights must be three nonnegative numbers")
    if abs(sum(prev_weights) - 1.0) > 1e-8:
        raise ValueError("prev_weights must sum to one")
    if cutoff.tzinfo is None or available_at.tzinfo is None or captured_at.tzinfo is None:
        raise ValueError("cutoff/available_at/captured_at must be timezone-aware")
    if available_at > cutoff or captured_at > cutoff:
        raise ValueError("input availability/capture is later than cutoff")
    if available_at < cutoff - timedelta(days=14):
        raise ValueError("input exceeds runner maximum freshness age")
    if not audit_status.strip():
        raise ValueError("audit_status is required")
    payload = {
        "feature_set": "price+macro",
        "obs_dim": 41,
        "features": [float(x) for x in features],
        "prev_weights": [float(x) for x in prev_weights],
        "feature_frame_date": frame_date,
        "feature_source": "Coinbase daily candles + reconstructed macro history",
    }
    fingerprint = "sha256:" + hashlib.sha256(_canonical(payload).encode()).hexdigest()
    return {
        "schema": INPUT_SCHEMA,
        "cutoff": cutoff.astimezone(timezone.utc).isoformat(),
        "available_at": available_at.astimezone(timezone.utc).isoformat(),
        "captured_at": captured_at.astimezone(timezone.utc).isoformat(),
        "audit_status": audit_status,
        "fingerprint": fingerprint,
        "source": "scripts/cpm_replay/build_weekly_input.py",
        "payload": payload,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--m2-store", type=Path)
    parser.add_argument("--cutoff", help="explicit UTC cutoff timestamp")
    parser.add_argument("--schedule", choices=("upcoming", "current"), default="upcoming")
    parser.add_argument("--captured-at", help="initial capture timestamp override")
    parser.add_argument("--audit-status", default=DEFAULT_AUDIT_STATUS)
    parser.add_argument("--now")
    parser.add_argument("--no-fetch", action="store_true")
    args = parser.parse_args()
    try:
        now = _parse_utc(args.now, "now") if args.now else datetime.now(timezone.utc)
        cutoff = (
            _parse_utc(args.cutoff, "cutoff")
            if args.cutoff
            else next_cutoff(now, args.schedule)
        )
        if cutoff.weekday() != CUTOFF_WEEKDAY or cutoff.time() != CUTOFF_TIME:
            raise ValueError("cutoff must be a Friday 00:10 UTC timestamp")
        update_market_data(args.data_dir, now, args.no_fetch)
        update_macro_data(args.data_dir, now, args.no_fetch)
        base = str(args.data_dir) + os.sep
        weekly_returns, frame_dates, _, _ = ppo_lib.load_data(base=base)
        _, feature_matrix, _, _ = ppo_lib.build_features(
            weekly_returns, frame_dates, base=base
        )
        frame = frame_dates[-1]
        available_at = (frame + pd.Timedelta(days=1)).to_pydatetime().replace(
            tzinfo=timezone.utc
        )
        captured_at = (
            _parse_utc(args.captured_at, "captured_at") if args.captured_at else now
        )
        document = build_input_document(
            features=[float(x) for x in feature_matrix[-1]],
            prev_weights=_default_prev_weights(args.m2_store),
            cutoff=cutoff,
            available_at=available_at,
            captured_at=captured_at,
            audit_status=args.audit_status,
            frame_date=frame.strftime("%Y-%m-%d"),
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        temp = args.out.with_name(args.out.name + ".tmp")
        temp.write_text(
            json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temp, args.out)
        print(
            json.dumps(
                {
                    "status": "written",
                    "cutoff": document["cutoff"],
                    "frame_date": document["payload"]["feature_frame_date"],
                    "available_at": document["available_at"],
                    "captured_at": document["captured_at"],
                    "audit_status": document["audit_status"],
                    "fingerprint": document["fingerprint"],
                    "out": str(args.out),
                },
                sort_keys=True,
            )
        )
        return 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
