#!/usr/bin/env python3
"""Build a forward-outcome price snapshot from Coinbase daily UTC candles.

Reads closed decisions from the forward ledger (read-only), looks up the
completed UTC daily close prices for BTC-USD and ETH-USD at each window
boundary, and writes a ``panicradar.forward_prices.v1`` JSON file for
``evaluate_forward_outcomes.py``. Missing candles are never forward-filled or
synthesized: decisions with incomplete endpoint prices are omitted so outcome
evaluation explicitly records them as unavailable.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from build_weekly_input import update_market_data  # noqa: E402
from weekly_inference import _parse_utc  # noqa: E402

PRICE_SCHEMA = "panicradar.forward_prices.v1"
DEFAULT_SOURCE = "Coinbase Exchange daily UTC close (ticker_daily_extended.pqt)"
ASSETS = ("BTC", "ETH", "USD")


def candle_date_for_window(boundary: datetime) -> date:
    """Return the last completed UTC daily candle date at or before boundary.

    Coinbase daily candles indexed on ``D`` cover ``[D 00:00Z, D+1 00:00Z)``,
    so their close is available at ``D+1 00:00Z`` — immediately preceding the
    Friday ``00:10Z`` window boundaries used by the weekly forward ledger.
    """
    utc = boundary.astimezone(timezone.utc)
    return utc.date() - timedelta(days=1)


def _candle_available_at(candle_day: date) -> datetime:
    return datetime.combine(candle_day + timedelta(days=1), time.min, timezone.utc)


def lookup_close_prices(market: pd.DataFrame, target_date: date) -> dict[str, float] | None:
    """Look up exact UTC daily closes for BTC-USD and ETH-USD on target_date."""
    if market.empty or "ticker" not in market.columns or "close" not in market.columns:
        return None
    stamp = pd.Timestamp(target_date)
    if stamp not in market.index:
        return None
    at_date = market.loc[[stamp]]
    closes: dict[str, float] = {}
    for asset, product in (("BTC", "BTC-USD"), ("ETH", "ETH-USD")):
        rows = at_date[at_date["ticker"] == product]
        if rows.empty:
            return None
        value = float(rows["close"].iloc[-1])
        if not math.isfinite(value) or value <= 0:
            return None
        closes[asset] = value
    return {"BTC": closes["BTC"], "ETH": closes["ETH"], "USD": 1.0}


def load_closed_decisions(ledger_path: Path, now: datetime) -> list[dict[str, Any]]:
    """Read published decisions whose return window has closed by now (read-only)."""
    if not ledger_path.is_file():
        raise ValueError("forward ledger file does not exist")
    now_utc = now.astimezone(timezone.utc)
    uri = ledger_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=2)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT decision_id, window_start, window_end "
            "FROM published_decisions ORDER BY rowid"
        ).fetchall()
    finally:
        conn.close()
    closed: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        try:
            end_dt = _parse_utc(item["window_end"], "window_end")
        except ValueError:
            continue
        if end_dt <= now_utc:
            closed.append(item)
    return closed


def build_price_document(
    *,
    decisions: list[dict[str, Any]],
    market: pd.DataFrame,
    now: datetime,
    source: str = DEFAULT_SOURCE,
) -> tuple[dict[str, Any], int]:
    """Build a ``panicradar.forward_prices.v1`` payload for closed decisions."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now_utc = now.astimezone(timezone.utc)
    items: list[dict[str, Any]] = []
    missing = 0
    for decision in decisions:
        start_dt = _parse_utc(decision["window_start"], "window_start")
        end_dt = _parse_utc(decision["window_end"], "window_end")
        if end_dt > now_utc or end_dt <= start_dt:
            continue
        start_day = candle_date_for_window(start_dt)
        end_day = candle_date_for_window(end_dt)
        if _candle_available_at(start_day) > start_dt or _candle_available_at(end_day) > end_dt:
            missing += 1
            continue
        if _candle_available_at(end_day) > now_utc:
            missing += 1
            continue
        start_prices = lookup_close_prices(market, start_day)
        end_prices = lookup_close_prices(market, end_day)
        if start_prices is None or end_prices is None:
            missing += 1
            continue
        items.append(
            {
                "decision_id": decision["decision_id"],
                "window_start": decision["window_start"],
                "window_end": decision["window_end"],
                "start": start_prices,
                "end": end_prices,
            }
        )
    document = {
        "schema": PRICE_SCHEMA,
        "source": source,
        "captured_at": now_utc.isoformat(),
        "items": items,
    }
    return document, missing


def _needs_market_refresh(
    decisions: list[dict[str, Any]], market: pd.DataFrame | None
) -> bool:
    if not decisions:
        return False
    if market is None or market.empty:
        return True
    max_date = pd.Timestamp(market.index.max()).date()
    needed = max(
        candle_date_for_window(_parse_utc(d["window_end"], "window_end"))
        for d in decisions
    )
    return max_date < needed


def _load_market_for_decisions(
    data_dir: Path, decisions: list[dict[str, Any]], now: datetime, no_fetch: bool
) -> pd.DataFrame:
    extended = data_dir / "ticker_daily_extended.pqt"
    market = pd.read_parquet(extended) if extended.is_file() else pd.DataFrame()
    if not no_fetch and _needs_market_refresh(decisions, market):
        market = update_market_data(data_dir, now, no_fetch=False)
    return market


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--now", help="UTC ISO timestamp override")
    parser.add_argument("--no-fetch", action="store_true")
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    args = parser.parse_args(argv)
    try:
        now = _parse_utc(args.now, "now") if args.now else datetime.now(timezone.utc)
        decisions = load_closed_decisions(args.ledger, now)
        market = _load_market_for_decisions(args.data_dir, decisions, now, args.no_fetch)
        document, missing = build_price_document(
            decisions=decisions, market=market, now=now, source=args.source
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        temp = args.out.with_name(args.out.name + ".tmp")
        temp.write_text(
            json.dumps(document, indent=2, sort_keys=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temp, args.out)
        print(
            json.dumps(
                {
                    "status": "written",
                    "out": str(args.out),
                    "captured_at": document["captured_at"],
                    "due_decisions": len(decisions),
                    "priced_items": len(document["items"]),
                    "missing_items": missing,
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
