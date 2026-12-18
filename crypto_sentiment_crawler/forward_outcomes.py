"""Explicit evaluator for closed forward-ledger return windows.

No price source or scheduler is provided here: callers must explicitly supply an
authorized, point-in-time price provider.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Protocol

from .forward_ledger import ASSETS, ForwardLedger


@dataclass(frozen=True)
class WindowPrices:
    start: Mapping[str, float] | None
    end: Mapping[str, float] | None
    source: str = ""


class PriceProvider(Protocol):
    def window_prices(self, decision: Mapping[str, object]) -> WindowPrices: ...


class FilePriceProvider:
    """Read-only, explicitly supplied JSON endpoint prices; never accesses network."""

    def __init__(self, path: str | Path):
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                raise ValueError("price file must contain an items array")
            if not isinstance(payload.get("source"), str) or not payload["source"].strip():
                raise ValueError("price file source is required")
            _date(payload.get("captured_at", ""))
            self.source = payload["source"]
            self._items = {}
            for item in payload["items"]:
                if not isinstance(item, dict) or not isinstance(item.get("decision_id"), str):
                    raise ValueError("invalid price item")
                start_time = _date(item.get("window_start", ""))
                end_time = _date(item.get("window_end", ""))
                start, end = _clean_prices(item.get("start")), _clean_prices(item.get("end"))
                if start_time >= end_time or start is None or end is None:
                    raise ValueError("invalid price window or prices")
                if item["decision_id"] in self._items:
                    raise ValueError("duplicate decision_id")
                self._items[item["decision_id"]] = (start_time, end_time, start, end)
        except (OSError, json.JSONDecodeError, TypeError, AttributeError) as exc:
            raise ValueError("unable to load valid price file") from exc

    def window_prices(self, decision: Mapping[str, object]) -> WindowPrices:
        item = self._items.get(decision.get("decision_id"))
        try:
            if (
                item is None
                or item[0] != _date(decision["window_start"])
                or item[1] != _date(decision["window_end"])
            ):
                return WindowPrices(None, None, self.source)
        except (ValueError, TypeError, KeyError):
            return WindowPrices(None, None, self.source)
        return WindowPrices(item[2], item[3], self.source)


def _date(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return result.astimezone(timezone.utc)


def _clean_prices(prices: object) -> dict[str, float] | None:
    if not isinstance(prices, Mapping) or tuple(prices) != ASSETS:
        return None
    if not all(
        not isinstance(prices[a], bool)
        and isinstance(prices[a], (int, float))
        and math.isfinite(prices[a])
        and prices[a] > 0
        for a in ASSETS
    ):
        return None
    return {a: float(prices[a]) for a in ASSETS}


def evaluate_due_decisions(
    ledger: ForwardLedger, price_provider: PriceProvider, now: datetime
) -> dict[str, object]:
    """Append outcomes for closed windows. Per-decision provider/data failures are explicit."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)
    summary: dict[str, object] = {
        "evaluated": 0, "open": 0, "already_realized": 0, "failed": 0,
        "idempotent": 0, "results": [],
    }
    results = summary["results"]
    assert isinstance(results, list)
    for decision in ledger.list_decisions():
        did = decision["decision_id"]
        if decision["status"] == "realized":
            summary["already_realized"] += 1
            continue
        try:
            end = _date(decision["window_end"])
        except (ValueError, TypeError, AttributeError):
            summary["failed"] += 1
            results.append({"decision_id": did, "result": "failed", "reason": "invalid window_end"})
            continue
        if end > now:
            summary["open"] += 1
            continue
        summary["evaluated"] += 1
        reason = "price data unavailable"
        try:
            prices = price_provider.window_prices(decision)
            start = _clean_prices(prices.start) if isinstance(prices, WindowPrices) else None
            end_prices = _clean_prices(prices.end) if isinstance(prices, WindowPrices) else None
            if start is None or end_prices is None:
                prices = None
        except Exception as exc:  # provider errors must not abort the batch
            prices = None
            reason = f"price provider error: {type(exc).__name__}"
        correction = bool(decision["outcomes"])
        # Stable recording time makes deterministic event retries byte-identical.
        recorded_at = end.isoformat()
        if prices is None:
            reason_hash = hashlib.sha256(reason.encode()).hexdigest()[:16]
            event_id = f"out:{did}:{decision['window_end']}:unavailable:{reason_hash}"
            try:
                inserted = ledger.append_outcome(
                    event_id=event_id, decision_id=did, recorded_at=recorded_at,
                    prices_start=None, prices_end=None, reason=reason, correction=correction,
                )
            except Exception as exc:
                summary["failed"] += 1
                results.append(
                    {"decision_id": did, "result": "failed", "reason": type(exc).__name__}
                )
                continue
            if not inserted:
                summary["idempotent"] += 1
            results.append({"decision_id": did, "result": "unavailable", "inserted": inserted})
            continue
        material = json.dumps([start, end_prices], separators=(",", ":"), sort_keys=False)
        digest = hashlib.sha256(material.encode()).hexdigest()
        try:
            inserted = ledger.append_outcome(
                event_id=f"out:{did}:{decision['window_end']}:realized:{digest}",
                decision_id=did, recorded_at=recorded_at,
                prices_start=start, prices_end=end_prices,
                reason="prices recovered" if correction else "", correction=correction,
            )
        except Exception as exc:
            summary["failed"] += 1
            results.append({"decision_id": did, "result": "failed", "reason": type(exc).__name__})
            continue
        if not inserted:
            summary["idempotent"] += 1
        results.append({"decision_id": did, "result": "realized", "inserted": inserted})
    return summary
