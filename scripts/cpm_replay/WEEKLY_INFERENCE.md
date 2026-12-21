# Private weekly inference pipeline (M2)

This module defines the private weekly materialization boundary for the early
yearly walk-forward macro PPO model (`ppo_macro_wf_early`). It is **not an
enabled production job**: this checkout has no provisioned point-in-time market
provider, approved trained checkpoint, or operating schedule. The CLI fails
closed and records the failed run rather than inventing an allocation.

## Contract

- Runs are disabled unless `PANICRADAR_PRIVATE_RUN=1` is set explicitly.
- `utc_cutoff(now)` selects the most recent completed Friday 00:10 UTC cutoff (ingest grace after the Thursday weekly frame's Friday 00:00 UTC daily close).
  Valid snapshots record this exact UTC ISO timestamp in `cutoff`.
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

`m2_adapters.py` provides offline prerequisite checks only. An explicitly
provided `panicradar.weekly_inputs.v1` JSON snapshot is read-only and requires
timezone-aware timestamps, object payload, and a `sha256:` fingerprint of
canonical JSON (sorted keys, compact separators, NaN forbidden). Its cutoff
must match the request. A `panicradar.checkpoint_manifest.v1` manifest checks
model/variant, nonempty version, relative artifact path, and SHA-256; it never
loads or executes the checkpoint.

```bash
python scripts/cpm_replay/m2_adapters.py --input-file captured-inputs.json
python scripts/cpm_replay/m2_adapters.py --checkpoint-manifest checkpoint.json
```

CLI output is metadata only, not input payload or checkpoint contents.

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
channel and backup/restore for the SQLite file. Same-cutoff immutability, default
14-day input freshness, optional `pit-audited` enforcement, and optional approved
version allowlisting are implemented. Before activation, external blockers remain:

- Provision and independently verify provider/checkpoint provenance and approval
  manifests; policy gates cannot establish the truth of caller-supplied metadata.
- Obtain approved, licensing-cleared real PIT input data and verify macro
  vintage validity; fixture snapshots are not production data.
- Implement a real model adapter that loads the approved checkpoint after
  manifest verification; manifest verification alone performs no inference.
- Make snapshot/event updates a single transaction and ensure failed events
  cannot prevent alert delivery; an older failure must not mask a newer valid
  cutoff, and a recovery must clear failure staleness.
- Provision durable private storage with verified backups, restore tests, and
  an independent failure-alert channel.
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

## Private checkpoint-backed run CLI

`run_weekly_inference.py` requires an existing captured input file and a hash-verified
checkpoint manifest. Set `PANICRADAR_PRIVATE_RUN=1` explicitly and invoke it manually;
there is no scheduler activation. The checkpoint format is
`panicradar.macro_policy_checkpoint.v1` (feature_set `price+macro`, obs_dim 41,
ensemble list of state/mu/sd members). Do not commit checkpoints or claim PIT audit
unless the input provenance supports it. The CLI requires PIT audit by default;
`--allow-non-pit-audit` is audit-only and must not be used for an operational run.

## Preflight and snapshot diagnostics

`verify_portfolio_activation.py` is a read-only preflight for captured input,
checkpoint manifest, checkpoint adapter dry-run inference, M2 store, forward ledger
and backup. Scheduler, alerting and restore-drill gates require explicit operator
acknowledgement; the preflight does not validate those claims. It returns nonzero
unless every gate passes or is acknowledged. `build_m2_snapshot_diagnostics.py`
converts a recorded M2 snapshot into panel-compatible diagnostics with recorded
cutoff/audit metadata while keeping unavailable evidence explicit.

## Server cron

`deploy/release.sh` installs `/opt/crypto-sentiment/scripts/portfolio-weekly.sh`
and weekly inference/outcome/backup cron entries. It is disabled by default via
`/opt/crypto-sentiment/portfolio.env` and requires explicit operator
acknowledgement flags plus a phase-scoped read-only activation preflight before
each job; failed weekly preflight records a failed attempt event via
`record_weekly_failure.py` without replacing the last valid snapshot. See
[`docs/PORTFOLIO_CRON.md`](../../docs/PORTFOLIO_CRON.md). The wrapper invokes the
existing crawler image (which includes worker Python code, not research data),
uses a lock/timeout, and logs to `/opt/crypto-sentiment/logs/portfolio-*.log`. The
M2 store uses rollback-journal (DELETE) mode so the API can read the current
snapshot from a read-only mount for `/api/portfolio/weekly-diagnostics`; historical
replay JSON is never mutated.
