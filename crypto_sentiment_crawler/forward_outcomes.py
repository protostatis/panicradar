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
from typing import Mapping, Protocol

from .forward_ledger import ASSETS, ForwardLedger


@dataclass(frozen=True)
class WindowPrices:
    start: Mapping[str, float] | None
    end: Mapping[str, float] | None
    source: str = ""


class PriceProvider(Protocol):
    def window_prices(self, decision: Mapping[str, object]) -> WindowPrices: ...


def _date(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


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
