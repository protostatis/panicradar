# Private weekly inference pipeline (M2)

This module defines the private weekly materialization boundary for the early
yearly walk-forward macro PPO model (`ppo_macro_wf_early`). It is **not an
enabled production job**: this checkout has no provisioned point-in-time market
provider, approved trained checkpoint, or operating schedule. The CLI fails
closed and records the failed run rather than inventing an allocation.

## Contract

- Runs are disabled unless `PANICRADAR_PRIVATE_RUN=1` is set explicitly.
- `utc_cutoff(now)` selects the most recent completed Monday 00:00 UTC cutoff.
  A provider returns inputs with their original availability and capture
  timestamps; timestamps later than the cutoff are rejected (no backdating).
- A model adapter exposes `version`, explicit `costs` (`cost_bps`,
  `cost_rule`), and ordered BTC/ETH/USD target weights. Validation rejects
  wrong model/variant, bad dates, missing provenance, non-finite/negative
  weights, a sum other than one beyond tolerance, and missing cost assumptions.
- The run ID hashes cutoff, model/variant/version, and input fingerprint.
  SQLite stores immutable snapshots, an atomic current pointer, and append-only
  run events. A retry for the same run is idempotent; a failed or late run
  cannot replace the last valid snapshot; a delayed run for an older cutoff
  remains in history but never regresses the visible current snapshot.
- `run_once(..., alert=callback)` records `published`/`failed` events and calls
  the operator alert hook. `status(now)` returns `available`, `stale` (older
  than nine days or after the latest recorded failure, retaining its original
  decision date), or `unavailable` when no valid publication exists.

## Commands and tests

```bash
cd scripts/cpm_replay
uv run --quiet --python 3.11 --with pytest python -m pytest \
  ../../tests/test_weekly_inference.py -q
# Inspect private state (empty is an explicit unavailable state):
uv run --quiet --python 3.11 python weekly_inference.py \
  --store var/private_weekly_portfolio.sqlite3 --status
```

The test suite includes a deterministic injected provider/model demonstration
of: a failed first run leaving status `unavailable`, a subsequent valid
recovery/publication, a late-input failure preserving the last valid snapshot,
operator alert recording, invalid model weights, idempotent retries, immutable
conflicts, and concurrent identical publications. Fakes are test-only and must
never be used in a scheduled job.

## Scheduling and activation blockers

A future private scheduler can invoke `run_once` (or the CLI once provider and
model adapters are wired) weekly after the cutoff, with an operator alert
channel and backup/restore for the SQLite file. Before activation:

- Resolve same-cutoff immutability: a different fingerprint/version at the
  same cutoff can currently replace the current pointer; M4 publication locks
  must be the authoritative decision record.
- Enforce input maximum age and required audit status; validate the model
  adapter identity against the approved checkpoint manifest instead of trusting
  a caller-supplied version string.
- Make snapshot/event updates a single transaction and ensure failed events
  cannot prevent alert delivery; an older failure must not mask a newer valid
  cutoff, and a recovery must clear failure staleness.
- Provision durable private storage with WAL-aware backups, restore tests,
  and an independent failure-alert channel.
- The provider must supply captured, time-stamped, licensing-cleared market
  and macro data; the model checkpoint must be approved. Macro history is
  currently reconstructed rather than point-in-time vintage; that audit remains
  required. Never commit raw provider datasets, seed runs or checkpoints.

## Model limits and handoff

The immutable JSON snapshot fields (`run_id`, `decision_date`, ordered
`assets`, `weights`, `model`, `variant`, `model_version`, `input_fingerprint`,
input timestamps/audit status, `costs`, `status`) are the integration seam for
M1/M3/M4. This is orchestration scaffolding with tested failure/recovery
behavior; it does not claim successful real inference, PIT macro validity, or
forward performance.
