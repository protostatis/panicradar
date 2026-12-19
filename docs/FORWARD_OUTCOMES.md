# Forward outcome evaluation

`evaluate_due_decisions` is an explicit, caller-invoked worker. It examines
published decisions in ledger order and evaluates only windows whose
`window_end` has passed. The module includes no network provider or scheduler;
missing/invalid prices and provider exceptions create an `unavailable` event,
never synthetic or zero prices.

Event IDs are deterministic: unavailable evaluations use
`out:{decision_id}:{window_end}:unavailable`; realized outcomes append a SHA-256
of the ordered start/end prices. Identical retries are ledger-idempotent.
Recovery or changed prices require a correction event; earlier events remain
immutable. Recording timestamps use window end so retries remain identical.

Before activation, supply an authorized production price source with documented
timestamps, provenance and point-in-time semantics. Establish backfill policy,
production database migration/backup procedures, and any scheduling/monitoring
separately. This worker is not a live signal and does not activate a provider.

## Explicit local-file evaluation

`FilePriceProvider` reads a caller-supplied JSON file only; it performs no network
access or writes. The top-level object requires `source`, timezone-aware
`captured_at`, and `items`. Each item has `decision_id`, exact `window_start` and
`window_end` matching the ledger decision, and ordered positive finite BTC/ETH/USD
`start` and `end` prices. Invalid files fail closed; a missing/mismatched item is
recorded as unavailable by the evaluator.

```sh
python scripts/cpm_replay/evaluate_forward_outcomes.py \
  --ledger forward-paper.sqlite --price-file authorized-prices.json \
  --now 2027-01-02T00:00:00Z                 # read-only dry-run
python scripts/cpm_replay/evaluate_forward_outcomes.py \
  --ledger forward-paper.sqlite --price-file authorized-prices.json --apply
```

Dry-run opens an existing ledger read-only; `--apply` explicitly appends outcomes.
Neither mode enables scheduling, live operation, production records, nor provider
activation. Validate provenance and point-in-time semantics independently.

No live provider, schedule, approved PIT data/checkpoint, backup automation, production
migration, or first forward publication has been activated. An empty ledger remains
empty until an eligible decision is explicitly published.
