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
