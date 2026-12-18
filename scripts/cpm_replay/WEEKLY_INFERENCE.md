# Private weekly inference prototype (M2)

This module provides the validation/materialization boundary, not an enabled production job. Runs are disabled unless `PANICRADAR_PRIVATE_RUN=1`; the CLI intentionally stops because this checkout has no provisioned PIT provider or trained checkpoint. A scheduler must run under private credentials/storage and alert on non-zero exit; do not configure or activate it from this prototype.

## Contract and safety

`weekly_inference.py` selects the most recent completed Monday 00:00 UTC cutoff. Provider implementations must return the original availability and capture timestamps (no backfill or timestamp advancement) and stable input fingerprint. The model adapter must identify its exact version and produce the fixed ordered BTC/ETH/USD universe. Validation rejects bad dates, model/variant, weights and missing provenance/cost assumptions. Run identity hashes cutoff, model/variant/version and input fingerprint. SQLite has immutable run rows and atomically switches its current pointer only after validation; reruns are idempotent and failed inference leaves the prior valid record intact. Current visibility becomes `stale` after nine days and retains the original decision date; no record means unavailable.

## Operations / verification

Run `uv run pytest tests/test_weekly_inference.py -q`. For a disposable local demonstration use the Python `materialize` API with a deterministic test provider/model and a temporary SQLite path; never use test fakes in scheduled jobs. CLI `uv run python scripts/cpm_replay/weekly_inference.py --enable-private-run` is expected to fail closed until a production adapter is provided. A real private schedule can invoke that entrypoint weekly (Monday after the cutoff) with the explicit enable flag and private state directory only after provider, checkpoint, notification, backup, restore and access controls are reviewed. Failed job: retain previous snapshot, inspect logs/provider timestamps/checkpoint version, repair cause, retry same cutoff; never edit dates to force validation.

## Model and research limits

The intended production adapter is the early-yearly walk-forward macro PPO (`ppo_macro/ppo_walkforward_early.py`, `ppo_macro/ppo_lib.py`), not a static allocation. Its actual model/checkpoint and PIT market/macro inputs are not present as deployable artifacts in this checkout; this prototype does not claim successful inference, validation, Macro point-in-time validity, or forward performance. The CPM GA/LSTM and macro PPO have distinct variants and costs; an adapter must state exact method and cost assumptions rather than combine or relabel them. Reconstructed macro data must be marked non-PIT/audit-limited. Supply checkpoints/data outside Git only after licensing and redistribution rights review; never commit raw provider data or trained weights. Torch and provider downloads are not needed by the orchestration tests.

## Handoff

The immutable JSON snapshot fields (`run_id`, `decision_date`, ordered `assets`, `weights`, `model`, `variant`, `model_version`, `input_fingerprint`, input timestamps/audit status, `costs`, `status`) are the M1/M3/M4 integration seam. M3 diagnostics can add separate records; M4 should consume published immutable runs and attach outcomes without changing historical decisions. The roadmap file referenced by contributor guidance was not present on origin/main at implementation time, so milestone criteria should be checked against the lead's roadmap PR before treating this as acceptance-complete.
