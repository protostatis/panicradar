# Forward paper ledger (M4 foundation)

`crypto_sentiment_crawler.forward_ledger.ForwardLedger` stores only decisions
explicitly published by a future approved publisher. It does not import replay
frames or initialize a series from historical data. Therefore an empty database
means **no published forward decisions**, not zero performance. The series begins
with the first eligible real publication.

## Rules and calculations

The SQLite schema is created idempotently by the module and is separate from the
crawler's sentiment migrations. `published_decisions.decision_id` is unique. An
identical retry is a no-op; reuse with any different immutable field is rejected.
Published rows are never updated. Outcome events are append-only; an identical
outcome retry is idempotent, while reusing an event ID for a different decision,
timestamp, reason, or payload is rejected. A later correction requires a new
event ID and is retained alongside the earlier evaluation. SQLite triggers also
abort direct UPDATE or DELETE statements against either table, including on
existing databases when opened by `ForwardLedger`. This makes the ledger
tamper-evident, not a substitute for database access controls or backups.

Timestamps must be timezone-aware and are normalized to UTC. Publisher must set
`input_cutoff <= published_at < window_start < window_end`.
Weights and benchmark vectors are ordered BTC, ETH, USD, nonnegative and sum to one.
The return window convention is an explicit half-open interval `[window_start,
window_end)` provided by the publisher; the cron publisher derives it deterministically
from the M2 cutoff as `[cutoff+7d, cutoff+14d)`, requires at least a 24h publication
lead, rejects timing overrides, and rejects timestamps not strictly after publication.
The ledger also rejects overlapping windows across published decisions atomically
(adjacent half-open windows are allowed). For price endpoints, asset simple return is `end/start-1`.
Portfolio gross return is target-weighted asset return. Turnover is L1 distance
from the explicitly recorded pre-decision holdings (avoids assuming target weights
are prior weights). Cost is `cost_bps/10000 * L1 turnover`, deducted from gross.
Benchmark return is target-weighted and uncosted; no model costs are charged to it.
Missing prices append an `unavailable` event, never a zero return. This API expects
caller-authorized window endpoint prices; it does not fetch or certify price data.

## Offline use

```python
from crypto_sentiment_crawler.forward_ledger import ForwardLedger
ledger = ForwardLedger("forward-paper.sqlite")
# Call publish(...) only after an eligible decision is actually published.
# append_outcome(...) only after window_end; correction=True appends a correction.
```

Tests use temporary/in-memory SQLite only. No production database was modified.
SQLite uniqueness and write transactions cover concurrent retries on a shared file;
Rollback-journal (DELETE) mode and a busy timeout are enabled so a clean
ledger can be read from a read-only directory/mount with `mode=ro`. The service currently uses SQLite through its
own async storage conventions, but this ledger is synchronous and not hooked into
service startup or migrations to avoid an unreviewed deployment schema change.

## Integration contract / outstanding

* M2 publisher must supply stable decision ID (idempotent for same model/cutoff),
  exact model+run version, immutable input cutoff/identity, publication time, weights,
  comparator weights, cost rule, prior holdings, and explicit next-window UTC bounds.
  Publish transaction must complete before `window_start`; revisions must use a new
  decision ID only for a distinct publication, never mutate prior record.
* Outcome job supplies validated, point-in-time endpoint prices and event ID after
  close. Corrections append and explain their reason. Price source/data identity
  should be included in a future outcome schema extension before operational use.
* M1/M3 read `get(decision_id)` or `list_decisions()` (publication order) from this
  ledger, label source as forward paper, preserve `pending`/`unavailable`, and
  never merge with replay.
* The disabled-by-default cron wrapper, phase preflights, read-only API/UI, and
  backup/admin CLIs are implemented; however no authorized data provider, live
  schedule activation, production migration, or real forward publication exists
  yet. This is engineering-ready, **not operational M4 completion**. No schedule
  was enabled and no production records were written.

## Local administration and publication CLI

`scripts/cpm_replay/forward_ledger_admin.py` supports `init`, read-only `status` and
`verify`, and `backup --out PATH` (SQLite online backup, destination must not exist).
Restore is intentionally manual: verify the backup, stop any writers, preserve the
live file, and perform an operator-reviewed restore. `publish_forward_snapshot.py`
reads current M2 and defaults to a no-write dry-run; only `--apply` writes the
ledger. Neither CLI activates production migration or scheduling.
