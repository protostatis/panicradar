"""Safe local administration for the forward paper SQLite ledger."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from crypto_sentiment_crawler.forward_ledger import ForwardLedger

TABLES = {"published_decisions", "outcome_events"}
TRIGGERS = {
    "published_decisions_no_update",
    "published_decisions_no_delete",
    "outcome_events_no_update",
    "outcome_events_no_delete",
}


def verify(path):
    c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        integrity = c.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        triggers = {x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
        if integrity != "ok" or not TABLES <= tables or not TRIGGERS <= triggers:
            raise ValueError("ledger integrity/schema verification failed")
        return {"integrity": integrity, "tables": sorted(TABLES), "triggers": sorted(TRIGGERS)}
    finally:
        c.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["init", "status", "verify", "backup"])
    p.add_argument("--ledger", required=True)
    p.add_argument("--out")
    a = p.parse_args()
    try:
        path = Path(a.ledger)
        if a.command == "init":
            db = ForwardLedger(path)
            db.close()
            result = verify(path)
        elif a.command == "verify":
            result = verify(path)
        elif a.command == "status":
            verify(path)
            c = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                result = {
                    "decisions": c.execute("select count(*) from published_decisions").fetchone()[
                        0
                    ],
                    "outcomes": c.execute("select count(*) from outcome_events").fetchone()[0],
                }
            finally:
                c.close()
        else:
            if not a.out:
                raise ValueError("--out required for backup")
            out = Path(a.out)
            if out.exists():
                raise ValueError("refusing to overwrite backup destination")
            verify(path)
            src = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            dst = sqlite3.connect(out)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            result = verify(out)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as e:
        print(json.dumps({"error": str(e)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
