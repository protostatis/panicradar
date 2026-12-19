"""Append-only SQLite ledger for genuinely published forward paper decisions.

This module is deliberately separate from replay artifacts. It never imports or
seeds historical decisions; callers must publish before the return window starts.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ASSETS = ("BTC", "ETH", "USD")


class LedgerError(ValueError):
    """Invalid or conflicting ledger operation."""


def _date(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise LedgerError(f"invalid ISO timestamp: {value!r}")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"invalid ISO timestamp: {value!r}") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise LedgerError("timestamps must include a timezone")
    return result.astimezone(timezone.utc)


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class ForwardLedger:
    """SQLite persistent ledger. Use a file path for durable multi-process storage."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.db = sqlite3.connect(str(path), timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=DELETE")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS published_decisions (
              decision_id TEXT PRIMARY KEY,
              published_at TEXT NOT NULL, model_version TEXT NOT NULL,
              run_id TEXT NOT NULL, weights_json TEXT NOT NULL,
              benchmark_json TEXT NOT NULL, cost_bps REAL NOT NULL,
              cost_rule TEXT NOT NULL, input_cutoff TEXT NOT NULL,
              input_identity TEXT NOT NULL, window_start TEXT NOT NULL,
              window_end TEXT NOT NULL, previous_weights_json TEXT NOT NULL,
              decision_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS outcome_events (
              event_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL REFERENCES published_decisions,
              recorded_at TEXT NOT NULL, status TEXT NOT NULL,
              payload_json TEXT NOT NULL, reason TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS outcome_by_decision
              ON outcome_events(decision_id, recorded_at, event_id);
            CREATE TRIGGER IF NOT EXISTS published_decisions_no_update
              BEFORE UPDATE ON published_decisions
              BEGIN SELECT RAISE(ABORT, 'published decisions are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS published_decisions_no_delete
              BEFORE DELETE ON published_decisions
              BEGIN SELECT RAISE(ABORT, 'published decisions cannot be deleted'); END;
            CREATE TRIGGER IF NOT EXISTS outcome_events_no_update
              BEFORE UPDATE ON outcome_events
              BEGIN SELECT RAISE(ABORT, 'outcome events are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS outcome_events_no_delete
              BEFORE DELETE ON outcome_events
              BEGIN SELECT RAISE(ABORT, 'outcome events cannot be deleted'); END;
        """)

    def close(self) -> None:
        self.db.close()

    def publish(
        self,
        *,
        decision_id: str,
        published_at: str,
        model_version: str,
        run_id: str,
        weights: Mapping[str, float],
        benchmark: Mapping[str, float],
        cost_bps: float,
        cost_rule: str,
        input_cutoff: str,
        input_identity: str,
        window_start: str,
        window_end: str,
        previous_weights: Mapping[str, float] | None = None,
    ) -> bool:
        """Insert a complete immutable publication; return False for identical retry."""
        pub, cutoff, start, end = map(_date, (published_at, input_cutoff, window_start, window_end))
        if (
            not decision_id
            or not model_version
            or not run_id
            or not input_identity
            or not cost_rule
        ):
            raise LedgerError("decision/model/run/input/cost identities are required")
        if cutoff > pub or start <= pub or end <= start:
            raise LedgerError("require input cutoff <= publication < window start < window end")

        def checked(values: Mapping[str, float], name: str) -> dict[str, float]:
            if tuple(values.keys()) != ASSETS:
                raise LedgerError(f"{name} asset order must be BTC, ETH, USD")
            vals = {k: float(values[k]) for k in ASSETS}
            if not all(math.isfinite(v) and v >= 0 for v in vals.values()):
                raise LedgerError(f"{name} must contain finite nonnegative weights")
            if abs(sum(vals.values()) - 1) > 1e-8:
                raise LedgerError(f"{name} weights must sum to one")
            return vals

        weights = checked(weights, "weights")
        benchmark = checked(benchmark, "benchmark")
        previous = checked(
            previous_weights or {a: float(a == "USD") for a in ASSETS}, "previous weights"
        )
        if not math.isfinite(float(cost_bps)) or cost_bps < 0:
            raise LedgerError("cost_bps must be finite and nonnegative")
        data = dict(
            decision_id=decision_id,
            published_at=pub.isoformat(),
            model_version=model_version,
            run_id=run_id,
            weights_json=_json(weights),
            benchmark_json=_json(benchmark),
            cost_bps=float(cost_bps),
            cost_rule=cost_rule,
            input_cutoff=cutoff.isoformat(),
            input_identity=input_identity,
            window_start=start.isoformat(),
            window_end=end.isoformat(),
            previous_weights_json=_json(previous),
        )
        canonical = _json(data)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT decision_json FROM published_decisions WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
            if row:
                if row[0] != canonical:
                    raise LedgerError(
                        "published decision is immutable; conflicting retry rejected"
                    )
                self.db.execute("ROLLBACK")
                return False
            overlap = self.db.execute(
                "SELECT decision_id FROM published_decisions "
                "WHERE window_start < ? AND window_end > ? LIMIT 1",
                (data["window_end"], data["window_start"]),
            ).fetchone()
            if overlap:
                raise LedgerError("return window overlaps an existing published decision")
            self.db.execute(
                """INSERT INTO published_decisions
                (decision_id,published_at,model_version,run_id,weights_json,benchmark_json,cost_bps,
                 cost_rule,input_cutoff,input_identity,window_start,window_end,previous_weights_json,decision_json)
                 VALUES (:decision_id,:published_at,:model_version,:run_id,:weights_json,
                 :benchmark_json,
                 :cost_bps,:cost_rule,:input_cutoff,:input_identity,:window_start,:window_end,
                  :previous_weights_json,:canonical)""",
                {**data, "canonical": canonical},
            )
            self.db.execute("COMMIT")
            return True
        except LedgerError:
            self.db.execute("ROLLBACK")
            raise
        except sqlite3.IntegrityError as exc:
            self.db.execute("ROLLBACK")
            row = self.db.execute(
                "SELECT decision_json FROM published_decisions WHERE decision_id=?", (decision_id,)
            ).fetchone()
            if row and row[0] == canonical:
                return False
            raise LedgerError("published decision conflicts with an existing immutable ID") from exc
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def append_outcome(
        self,
        *,
        event_id: str,
        decision_id: str,
        recorded_at: str,
        prices_start: Mapping[str, float] | None,
        prices_end: Mapping[str, float] | None,
        reason: str = "",
        correction: bool = False,
    ) -> bool:
        """Append an outcome/correction. Missing prices append unavailable, never zero."""
        rec = _date(recorded_at)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT * FROM published_decisions WHERE decision_id=?", (decision_id,)
            ).fetchone()
            if row is None:
                raise LedgerError("unknown decision")
            end = _date(row["window_end"])
            if rec < end:
                raise LedgerError("outcomes cannot be recorded before the return window closes")
            prior = self.db.execute(
                "SELECT 1 FROM outcome_events WHERE decision_id=?", (decision_id,)
            ).fetchone()
            payload: dict[str, Any] = {}
            status = "unavailable"
            if prices_start is not None and prices_end is not None:

                def valid(p: Mapping[str, float]) -> dict[str, float]:
                    if not isinstance(p, Mapping) or tuple(p.keys()) != ASSETS:
                        raise LedgerError("price asset order must be BTC, ETH, USD")
                    try:
                        out = {k: float(p[k]) for k in ASSETS}
                    except (TypeError, ValueError) as exc:
                        raise LedgerError("prices must be numeric") from exc
                    if any(not math.isfinite(v) or v <= 0 for v in out.values()):
                        raise LedgerError("prices must be finite and positive")
                    return out

                ps, pe = valid(prices_start), valid(prices_end)
                returns = {a: pe[a] / ps[a] - 1 for a in ASSETS}
                w = json.loads(row["weights_json"])
                b = json.loads(row["benchmark_json"])
                prev = json.loads(row["previous_weights_json"])
                turnover = sum(abs(w[a] - prev[a]) for a in ASSETS)
                gross = sum(w[a] * returns[a] for a in ASSETS)
                benchmark_return = sum(b[a] * returns[a] for a in ASSETS)
                net = gross - float(row["cost_bps"]) / 10000 * turnover
                payload = dict(
                    asset_returns=returns,
                    portfolio_gross=gross,
                    turnover_l1=turnover,
                    cost_return=float(row["cost_bps"]) / 10000 * turnover,
                    portfolio_net=net,
                    benchmark_return=benchmark_return,
                    prices_start=ps,
                    prices_end=pe,
                )
                status = "realized"
            encoded = _json(payload)
            existing = self.db.execute(
                "SELECT decision_id,recorded_at,status,payload_json,reason "
                "FROM outcome_events WHERE event_id=?",
                (event_id,),
            ).fetchone()
            if existing:
                expected = (decision_id, rec.isoformat(), status, encoded, reason)
                if tuple(existing) == expected:
                    self.db.execute("ROLLBACK")
                    return False
                raise LedgerError("event ID already used with different content")
            if prior and not correction:
                raise LedgerError("subsequent outcome requires correction=True")
            self.db.execute(
                "INSERT INTO outcome_events VALUES (?,?,?,?,?,?)",
                (event_id, decision_id, rec.isoformat(), status, encoded, reason),
            )
            self.db.execute("COMMIT")
            return True
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def list_decisions(self) -> list[dict[str, Any]]:
        """Return published decisions in publication order with outcome state."""
        rows = self.db.execute(
            "SELECT decision_id FROM published_decisions ORDER BY rowid"
        ).fetchall()
        return [self.get(row["decision_id"]) for row in rows]

    def get(self, decision_id: str) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT * FROM published_decisions WHERE decision_id=?", (decision_id,)
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result.pop("decision_json")
        result["weights"] = json.loads(result.pop("weights_json"))
        result["benchmark"] = json.loads(result.pop("benchmark_json"))
        result["previous_weights"] = json.loads(result.pop("previous_weights_json"))
        events = self.db.execute(
            "SELECT * FROM outcome_events WHERE decision_id=? ORDER BY rowid", (decision_id,)
        ).fetchall()
        result["outcomes"] = [
            dict(event, payload=json.loads(event["payload_json"])) for event in events
        ]
        result["status"] = events[-1]["status"] if events else "pending"
        result["current_outcome"] = json.loads(events[-1]["payload_json"]) if events else None
        return result
